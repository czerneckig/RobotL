use anyhow::{Context, Result};
use std::fs::{File, OpenOptions};
use std::io::Write;
use std::os::unix::io::AsRawFd;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

const I2C_SLAVE: u64 = 0x0703;
const PCA9685_MODE1: u8 = 0x00;
const PCA9685_PRESCALE: u8 = 0xFE;
const LED0_ON_L: u8 = 0x06;

pub struct NeckConfig {
    pub i2c_bus: String,
    pub i2c_address: u16,
    pub pan_channel: u8,
    pub tilt_channel: u8,
    pub pan_center: i32,
    pub tilt_center: i32,
    pub pan_min: i32,
    pub pan_max: i32,
    pub tilt_min: i32,
    pub tilt_max: i32,
    pub step_degrees: i32,
}

impl Default for NeckConfig {
    fn default() -> Self {
        Self {
            i2c_bus: "/dev/i2c-1".to_string(),
            i2c_address: 0x7F, // Domyślny adres płytki Grove PCA9685
            pan_channel: 0,
            tilt_channel: 1,
            pan_center: 90,
            tilt_center: 90,
            pan_min: 30,
            pan_max: 150,
            tilt_min: 60,
            tilt_max: 120,
            step_degrees: 25,
        }
    }
}

pub struct Pca9685 {
    file: File,
}

impl Pca9685 {
    pub fn new(bus: &str, address: u16) -> Result<Self> {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .open(bus)
            .with_context(|| format!("Nie można otworzyć magistrali I2C {}", bus))?;

        unsafe {
            if libc::ioctl(file.as_raw_fd(), I2C_SLAVE, address as libc::c_ulong) < 0 {
                anyhow::bail!("Nie można ustawić adresu I2C 0x{:02X}", address);
            }
        }

        let mut dev = Self { file };
        dev.init()?;
        Ok(dev)
    }

    fn init(&mut self) -> Result<()> {
        // Reset i uśpienie, by ustawić preskaler na 50 Hz (20ms okres dla serw)
        self.write_byte(PCA9685_MODE1, 0x10)?; // Sleep
        let prescale_val: u8 = 121; // ~50 Hz przy oscylatorze 25 MHz
        self.write_byte(PCA9685_PRESCALE, prescale_val)?;
        self.write_byte(PCA9685_MODE1, 0x00)?; // Wake up
        thread::sleep(Duration::from_millis(5));
        self.write_byte(PCA9685_MODE1, 0xA1)?; // Auto-increment + restart
        Ok(())
    }

    fn write_byte(&mut self, reg: u8, val: u8) -> Result<()> {
        self.file.write_all(&[reg, val])?;
        Ok(())
    }

    pub fn set_pwm(&mut self, channel: u8, on: u16, off: u16) -> Result<()> {
        let reg = LED0_ON_L + 4 * channel;
        let data = [
            reg,
            (on & 0xFF) as u8,
            ((on >> 8) & 0xFF) as u8,
            (off & 0xFF) as u8,
            ((off >> 8) & 0xFF) as u8,
        ];
        self.file.write_all(&data)?;
        Ok(())
    }

    pub fn set_servo_angle(&mut self, channel: u8, angle_deg: i32) -> Result<()> {
        let clamped = angle_deg.clamp(0, 180);
        // Mapowanie kąta 0..180 na czas impulsu 500..2500 µs (w krokach PCA9685 0..4095 dla 20ms)
        let pulse_us = 500.0 + (clamped as f32 / 180.0) * 2000.0;
        let off_ticks = ((pulse_us / 20000.0) * 4096.0).round() as u16;
        self.set_pwm(channel, 0, off_ticks)
    }
}

pub struct NeckController {
    config: NeckConfig,
    pca: Arc<Mutex<Option<Pca9685>>>,
    pan_angle: Arc<Mutex<i32>>,
    tilt_angle: Arc<Mutex<i32>>,
}

impl NeckController {
    pub fn new(config: NeckConfig) -> Self {
        let pan = config.pan_center;
        let tilt = config.tilt_center;

        let pca = match Pca9685::new(&config.i2c_bus, config.i2c_address) {
            Ok(mut p) => {
                let _ = p.set_servo_angle(config.pan_channel, pan);
                let _ = p.set_servo_angle(config.tilt_channel, tilt);
                println!("[Neck] Pomyślnie zainicjalizowano sterownik PCA9685 na I2C 0x{:02X}", config.i2c_address);
                Some(p)
            }
            Err(e) => {
                eprintln!("[Neck] Ostrzeżenie: Inicjalizacja PCA9685 nie powiodła się: {}", e);
                None
            }
        };

        Self {
            config,
            pca: Arc::new(Mutex::new(pca)),
            pan_angle: Arc::new(Mutex::new(pan)),
            tilt_angle: Arc::new(Mutex::new(tilt)),
        }
    }

    pub fn move_head(&self, direction: &str, amount: Option<i32>) -> serde_json::Value {
        let step = amount.unwrap_or(self.config.step_degrees);

        let cur_pan = *self.pan_angle.lock().unwrap();
        let cur_tilt = *self.tilt_angle.lock().unwrap();

        let (target_pan, target_tilt) = match direction {
            "center" => (self.config.pan_center, self.config.tilt_center),
            "left" => (cur_pan + step, cur_tilt),
            "right" => (cur_pan - step, cur_tilt),
            "up" => (cur_pan, cur_tilt - step),
            "down" => (cur_pan, cur_tilt + step),
            _ => return serde_json::json!({"status": "error", "message": format!("Nieznany kierunek: {}", direction)}),
        };

        let clamped_pan = target_pan.clamp(self.config.pan_min, self.config.pan_max);
        let clamped_tilt = target_tilt.clamp(self.config.tilt_min, self.config.tilt_max);

        *self.pan_angle.lock().unwrap() = clamped_pan;
        *self.tilt_angle.lock().unwrap() = clamped_tilt;

        let pca_clone = Arc::clone(&self.pca);
        let pan_ch = self.config.pan_channel;
        let tilt_ch = self.config.tilt_channel;

        thread::spawn(move || {
            let mut lock = pca_clone.lock().unwrap();
            if let Some(ref mut pca) = *lock {
                let _ = pca.set_servo_angle(pan_ch, clamped_pan);
                let _ = pca.set_servo_angle(tilt_ch, clamped_tilt);
            }
        });

        serde_json::json!({
            "status": "success",
            "message": format!("Głowa ruszona: {}", direction),
            "pan": clamped_pan,
            "tilt": clamped_tilt
        })
    }

    pub fn nod(&self) -> serde_json::Value {
        let pca_clone = Arc::clone(&self.pca);
        let tilt_ch = self.config.tilt_channel;
        let center = *self.tilt_angle.lock().unwrap();

        thread::spawn(move || {
            let mut lock = pca_clone.lock().unwrap();
            if let Some(ref mut pca) = *lock {
                for _ in 0..2 {
                    let _ = pca.set_servo_angle(tilt_ch, center - 15);
                    thread::sleep(Duration::from_millis(150));
                    let _ = pca.set_servo_angle(tilt_ch, center + 10);
                    thread::sleep(Duration::from_millis(150));
                    let _ = pca.set_servo_angle(tilt_ch, center);
                    thread::sleep(Duration::from_millis(100));
                }
            }
        });

        serde_json::json!({"status": "success", "message": "Robot kiwa głową (tak)"})
    }

    pub fn shake(&self) -> serde_json::Value {
        let pca_clone = Arc::clone(&self.pca);
        let pan_ch = self.config.pan_channel;
        let center = *self.pan_angle.lock().unwrap();

        thread::spawn(move || {
            let mut lock = pca_clone.lock().unwrap();
            if let Some(ref mut pca) = *lock {
                for _ in 0..2 {
                    let _ = pca.set_servo_angle(pan_ch, center + 20);
                    thread::sleep(Duration::from_millis(150));
                    let _ = pca.set_servo_angle(pan_ch, center - 20);
                    thread::sleep(Duration::from_millis(150));
                    let _ = pca.set_servo_angle(pan_ch, center);
                    thread::sleep(Duration::from_millis(100));
                }
            }
        });

        serde_json::json!({"status": "success", "message": "Robot kręci głową (nie)"})
    }
}
