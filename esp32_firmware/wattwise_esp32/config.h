#ifndef WATTWISE_CONFIG_H
#define WATTWISE_CONFIG_H

// ============================================================================
// 1. WI-FI & FASTAPI SERVER CONFIGURATION (EDIT BEFORE FLASHING)
// ============================================================================
// Connect ESP32 and laptop to the SAME Wi-Fi network.
// NEVER use "localhost" or "127.0.0.1" here — use your laptop's LAN IPv4 IP!
// Check your laptop LAN IP via `ipconfig` (Windows) or Page 8 of the dashboard.
#define WIFI_SSID           "YOUR_WIFI_SSID"
#define WIFI_PASSWORD       "YOUR_WIFI_PASSWORD"
#define SERVER_LAN_IP       "192.168.1.100"
#define SERVER_PORT         8000
#define DEVICE_ID           "esp32_01"

// ============================================================================
// 2. HARDWARE PIN ASSIGNMENTS (ESP32 DevKit V1)
// ============================================================================
#define PIN_I2C_SDA         21  // Shared I2C bus for both INA219 sensors
#define PIN_I2C_SCL         22

#define INA219_LED_ADDR     0x40 // INA219 #1 (A0=GND, A1=GND) -> 12V LED Strip
#define INA219_FAN_ADDR     0x41 // INA219 #2 (A0=VCC, A1=GND) -> 12V PWM Fan

#define PIN_LD2410_RX       16  // ESP32 RX2 <- LD2410C TX
#define PIN_LD2410_TX       17  // ESP32 TX2 -> LD2410C RX
#define PIN_LD2410_OUT      27  // Optional digital presence pin fallback

#define PIN_DHT22           4   // DHT22 / AM2302 Data Pin (with 10k pull-up)
#define DHT_TYPE            DHT22

#define PIN_LED_PWM         25  // MOSFET Gate Driver PWM for 12V LED Strip
#define PIN_FAN_PWM         26  // 4-Wire Fan PWM Control Pin (25 kHz)

// ============================================================================
// 3. PWM & TIMING SETTINGS
// ============================================================================
#define LED_PWM_FREQ_HZ     5000   // 5 kHz flicker-free MOSFET dimming
#define FAN_PWM_FREQ_HZ     25000  // 25 kHz Intel 4-wire PWM fan specification
#define PWM_RES_BITS        8      // 0 - 255 duty cycle

#define TELEMETRY_INTERVAL_MS   2000 // Send HTTP POST /readings every 2 seconds
#define CONTROL_POLL_MS         2000 // Poll GET /control/status every 2 seconds
#define WIFI_RECONNECT_MS       5000

#endif // WATTWISE_CONFIG_H
