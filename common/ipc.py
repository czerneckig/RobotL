"""Moduł komunikacji międzyprocesowej (IPC) dla RobotL.

Umożliwia asynchroniczną i niskopoziomową komunikację pomiędzy procesem Mózgu (Brain - AI / mowa)
a procesem Ciała (Body - wyświetlacze, serwomechanizmy, odtwarzacz multimediów)
za pomocą gniazd uniksowych (UNIX Domain Sockets).
"""

import asyncio
import json
import os
import time
import uuid
from typing import Any, Callable, Coroutine, Dict, Optional


class BodyServer:
    """Serwer IPC działający w procesie Ciała (Body).
    
    Odbiera strumień lip-sync (ruchy ust) oraz komendy sterowania sprzętem
    (ruch głową, multimedia, wyłączenie) od Mózgu (Brain).
    """

    def __init__(self, socket_path: str = "/tmp/robotl_body.sock"):
        self.socket_path = socket_path
        self._server = None
        self._clients: set[asyncio.StreamWriter] = set()
        self._handlers: Dict[str, Callable[[Dict[str, Any]], Coroutine[Any, Any, Dict[str, Any]]]] = {}
        self._lip_sync_callback: Optional[Callable[[float], None]] = None
        self._running = False

    def register_handler(self, action: str, handler: Callable[[Dict[str, Any]], Coroutine[Any, Any, Dict[str, Any]]]):
        """Rejestruje funkcję asynchroniczną dla danej komendy."""
        self._handlers[action] = handler

    def set_lip_sync_callback(self, callback: Callable[[float], None]):
        """Ustawia szybki callback dla danych lip-sync (otwarcie ust 0.0 - 1.0)."""
        self._lip_sync_callback = callback

    async def start(self):
        """Uruchamia serwer gniazda UNIX."""
        # Usuń stary plik gniazda, jeśli istnieje
        if os.path.exists(self.socket_path):
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass

        self._running = True
        self._server = await asyncio.start_unix_server(
            self._handle_client,
            path=self.socket_path
        )
        # Ustaw uprawnienia do gniazda
        try:
            os.chmod(self.socket_path, 0o777)
        except OSError:
            pass
        print(f"[IPC Server] Serwer IPC Body nasłuchuje na {self.socket_path}", flush=True)

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._clients.add(writer)
        print("[IPC Server] Połączono klienta (Brain)", flush=True)
        buffer = ""

        try:
            while self._running:
                data = await reader.read(4096)
                if not data:
                    break

                buffer += data.decode("utf-8", errors="ignore")
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                        msg_type = msg.get("type")

                        if msg_type == "lip_sync":
                            # Szybka ścieżka dla lip-sync (zero opóźnień)
                            val = float(msg.get("val", 0.0))
                            if self._lip_sync_callback:
                                self._lip_sync_callback(val)

                        elif msg_type == "cmd":
                            # Komenda wymagająca wykonania i odpowiedzi
                            asyncio.create_task(self._process_command(msg, writer))

                    except json.JSONDecodeError:
                        pass
                    except Exception as e:
                        print(f"[IPC Server] Błąd przetwarzania wiadomości: {e}", flush=True)

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[IPC Server] Błąd połączenia z klientem: {e}", flush=True)
        finally:
            self._clients.discard(writer)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            print("[IPC Server] Rozłączono klienta (Brain)", flush=True)

    async def _process_command(self, msg: Dict[str, Any], writer: asyncio.StreamWriter):
        cmd_id = msg.get("id")
        action = msg.get("action")
        params = msg.get("params", {})

        handler = self._handlers.get(action)
        if handler:
            try:
                result = await handler(params)
                response = {
                    "type": "res",
                    "id": cmd_id,
                    "success": True,
                    "result": result
                }
            except Exception as e:
                response = {
                    "type": "res",
                    "id": cmd_id,
                    "success": False,
                    "error": str(e)
                }
        else:
            response = {
                "type": "res",
                "id": cmd_id,
                "success": False,
                "error": f"Nieznana akcja: {action}"
            }

        try:
            payload = (json.dumps(response) + "\n").encode("utf-8")
            writer.write(payload)
            await writer.drain()
        except Exception as e:
            print(f"[IPC Server] Błąd wysyłania odpowiedzi: {e}", flush=True)

    async def broadcast_event(self, event_name: str, data: Dict[str, Any] = None):
        """Wysyła zdarzenie do wszystkich podłączonych klientów."""
        payload = (json.dumps({
            "type": "evt",
            "name": event_name,
            "data": data or {}
        }) + "\n").encode("utf-8")

        for writer in list(self._clients):
            try:
                writer.write(payload)
                await writer.drain()
            except Exception:
                self._clients.discard(writer)

    async def stop(self):
        """Zatrzymuje serwer i zwalnia zasoby."""
        self._running = False
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

        for writer in list(self._clients):
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
        self._clients.clear()

        if os.path.exists(self.socket_path):
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass
        print("[IPC Server] Serwer zatrzymany.", flush=True)


class BodyClient:
    """Klient IPC używany w procesie Mózgu (Brain).
    
    Wysyła dane lip-sync oraz wywołuje komendy sprzętowe (ruchy, multimedia) w Ciele.
    """

    def __init__(self, socket_path: str = "/tmp/robotl_body.sock"):
        self.socket_path = socket_path
        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._pending_requests: Dict[str, asyncio.Future] = {}
        self._event_handlers: Dict[str, list[Callable[[Dict[str, Any]], None]]] = {}
        self._connected = False
        self._running = True
        self._listen_task: Optional[asyncio.Task] = None
        self._reconnect_task: Optional[asyncio.Task] = None

    @property
    def is_connected(self) -> bool:
        return self._connected and self._writer is not None

    async def connect(self, retry_count: int = 5, retry_delay: float = 1.0) -> bool:
        """Łączy się z serwerem IPC Body."""
        for attempt in range(1, retry_count + 1):
            if not os.path.exists(self.socket_path):
                if attempt < retry_count:
                    await asyncio.sleep(retry_delay)
                    continue
                else:
                    return False

            try:
                self._reader, self._writer = await asyncio.open_unix_connection(self.socket_path)
                self._connected = True
                self._listen_task = asyncio.create_task(self._listen_loop())
                print(f"[IPC Client] Połączono z Body na {self.socket_path}", flush=True)
                return True
            except Exception as e:
                if attempt < retry_count:
                    await asyncio.sleep(retry_delay)
                else:
                    print(f"[IPC Client] Nie udało się połączyć z Body: {e}", flush=True)
                    return False
        return False

    def send_lip_sync(self, openness: float):
        """Wysyła natychmiastową wartość otwarcia ust (0.0 - 1.0) bez blokowania."""
        if not self._connected or not self._writer:
            return

        try:
            msg = json.dumps({"type": "lip_sync", "val": round(openness, 3)}) + "\n"
            self._writer.write(msg.encode("utf-8"))
            # Nie używamy await writer.drain() dla lip-sync, by nie blokować wątku audio
        except Exception:
            self._connected = False

    async def execute_command(self, action: str, params: Dict[str, Any] = None, timeout: float = 5.0) -> Dict[str, Any]:
        """Wysyła komendę do Body i czeka na odpowiedź."""
        if not self.is_connected:
            return {
                "status": "error",
                "message": "Body (ciało robota) nie jest połączone przez IPC."
            }

        cmd_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        self._pending_requests[cmd_id] = fut

        msg = {
            "type": "cmd",
            "id": cmd_id,
            "action": action,
            "params": params or {}
        }

        try:
            payload = (json.dumps(msg) + "\n").encode("utf-8")
            self._writer.write(payload)
            await self._writer.drain()

            res = await asyncio.wait_for(fut, timeout=timeout)
            return res
        except asyncio.TimeoutError:
            return {
                "status": "error",
                "message": f"Przekroczono limit czasu oczekiwania na odpowiedź od Body dla akcji '{action}'."
            }
        except Exception as e:
            return {
                "status": "error",
                "message": f"Błąd komunikacji z Body: {e}"
            }
        finally:
            self._pending_requests.pop(cmd_id, None)

    async def _listen_loop(self):
        buffer = ""
        try:
            while self._running and self._reader:
                data = await self._reader.read(4096)
                if not data:
                    break

                buffer += data.decode("utf-8", errors="ignore")
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                        msg_type = msg.get("type")

                        if msg_type == "res":
                            cmd_id = msg.get("id")
                            fut = self._pending_requests.get(cmd_id)
                            if fut and not fut.done():
                                if msg.get("success", False):
                                    fut.set_result(msg.get("result", {"status": "success"}))
                                else:
                                    fut.set_result({"status": "error", "message": msg.get("error", "Błąd wykonania")})

                        elif msg_type == "evt":
                            event_name = msg.get("name")
                            event_data = msg.get("data", {})
                            handlers = self._event_handlers.get(event_name, [])
                            for h in handlers:
                                try:
                                    h(event_data)
                                except Exception as e:
                                    print(f"[IPC Client] Błąd obsługi zdarzenia {event_name}: {e}", flush=True)

                    except Exception as e:
                        print(f"[IPC Client] Błąd parsowania odpowiedzi z Body: {e}", flush=True)

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[IPC Client] Utracono połączenie z Body: {e}", flush=True)
        finally:
            self._connected = False
            # Odpowiedz błędem na wiszące żądania
            for fut in list(self._pending_requests.values()):
                if not fut.done():
                    fut.set_result({"status": "error", "message": "Utracono połączenie z Body"})
            self._pending_requests.clear()

    def on_event(self, event_name: str, handler: Callable[[Dict[str, Any]], None]):
        """Rejestruje obsługę zdarzeń przychodzących z Body."""
        if event_name not in self._event_handlers:
            self._event_handlers[event_name] = []
        self._event_handlers[event_name].append(handler)

    async def close(self):
        """Zamyka połączenie klienta."""
        self._running = False
        self._connected = False
        if self._listen_task:
            self._listen_task.cancel()
        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
            self._writer = None
            self._reader = None
