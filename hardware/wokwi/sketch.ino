/*
 * FaceAttend-IoT - MACH TONG THE ALL-IN-ONE (2 Man hinh LCD 20x4 I2C sac net)
 *
 * Phan cung tren 1 mach ESP32 DevKit:
 *   1. LCD 1 (0x27 - Nen xanh duong): Hien thi Ket qua cham cong (tu ca Khuon mat AI lan The RFID)
 *   2. LCD 2 (0x26 - Nen xanh la): Hien thi Trang thai he thong (Tram, WiFi, MQTT, OK/ERR, Cua)
 *   3. Cum Camera AI + Anti-Spoofing (qua cau noi MQTT scripts/wokwi_bridge.py):
 *      - Cam bien chuyen dong PIR (GPIO35) hoac phim 'C' chup anh tu webcam may tinh
 *      - Dong goi header nhi phan 16 byte chuan att_codec ('FA', v1, CRC-16)
 *   4. Cum Kiem soat ra vao & Bao dong:
 *      - Dau doc the RFID MFRC522 (SPI CS=5, RST noi 3V3) + Ban phim 4x4 nhap PIN
 *      - Relay khoa cua (GPIO16) + Cong tac cua tu (GPIO34) + Coi (GPIO17) + LED bao dong (GPIO2)
 *      - Servo canh cua (GPIO4): quay 90 do khi khoa mo hoac khi cong tac cua bao cua dang mo
 *
 * Ket noi MQTT hai chieu (dong bo ca Web Kiosk / Desktop lan RFID):
 *   python -u scripts/wokwi_bridge.py --topic faceattend-do81edp
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <SPI.h>
#include <MFRC522.h>
#include <LiquidCrystal_I2C.h>
#include <Keypad.h>

// ======= TOPIC_ID khop tham so --topic cua scripts/wokwi_bridge.py =======
const char *TOPIC_ID  = "faceattend-do81edp";
const char *MQTT_HOST = "broker.hivemq.com";
const char *STATION_ID = "station-01";  // cua chinh; lap them cua khac thi doi ID nay cho mach do
const uint16_t CAM_DEVICE_ID = 2;

// ---- so do chan ----
#define PIN_SDA 21
#define PIN_SCL 22
#define PIN_RC522_SS 5
#define PIN_SERVO 4   // canh cua; chan RST cua RC522 noi thang 3V3 de nhuong GPIO nay
#define PIN_SCK 18
#define PIN_MISO 19
#define PIN_MOSI 23
#define PIN_RELAY 16
#define PIN_BUZZER 17
#define PIN_DOOR 34
#define PIN_PIR 35
#define PIN_FLASH 12
#define PIN_ALARM_LED 2
#define PIN_ROW1 13
#define PIN_ROW2 14
#define PIN_ROW3 27
#define PIN_ROW4 26
#define PIN_COL1 25
#define PIN_COL2 33
#define PIN_COL3 32
#define PIN_COL4 15

const byte ROWS = 4, COLS = 4;
char KEYS[ROWS][COLS] = {
  {'1', '2', '3', 'A'},
  {'4', '5', '6', 'B'},
  {'7', '8', '9', 'C'},
  {'*', '0', '#', 'D'},
};
byte rowPins[ROWS] = {PIN_ROW1, PIN_ROW2, PIN_ROW3, PIN_ROW4};
byte colPins[COLS] = {PIN_COL1, PIN_COL2, PIN_COL3, PIN_COL4};

Keypad keypad(makeKeymap(KEYS), rowPins, colPins, ROWS, COLS);
MFRC522 rfid(PIN_RC522_SS, MFRC522::UNUSED_PIN);  // RST = 3V3, thu vien reset bang lenh
LiquidCrystal_I2C lcdMain(0x27, 20, 4);    // LCD 1: Ket qua cham cong (Xanh duong)
LiquidCrystal_I2C lcdStatus(0x26, 20, 4);  // LCD 2: Trang thai & Thong ke (Xanh la)
WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

// ---- Trang thai he thong ----
enum UiState { ST_READY, ST_WAIT_REPLY, ST_PIN, ST_RESULT, ST_DOOR_ALARM };
UiState uiState = ST_READY;

String curUid = "";
String pinBuf = "";
unsigned long waitReplySince = 0;
unsigned long showResultUntil = 0;
unsigned long unlockUntil = 0;
unsigned long alarmLedUntil = 0;
unsigned long flashLedUntil = 0;
unsigned long lastCamMs = 0;
unsigned long lastDisplayMs = 0;

// Ket qua /result dang cho xem /display cung luot co toi khong
const unsigned long RESULT_WAIT_MS = 1500;
unsigned long pendingSince = 0;
unsigned long pendingUnlock = 0;
String pendingDecision = "";
String pendingLines[4] = {"", "", "", ""};

unsigned long lastHb = 0;
unsigned long lastMqttTry = 0;
int lastDoor = -1;
int lastPir = LOW;
int doorAngle = -1;  // goc canh cua hien tai: 90 = dong (nam sat than servo), 0 = mo (vuong goc)

unsigned long okCount = 0;
unsigned long denyCount = 0;
String lastSource = "SYS";

String mainLines[4] = {"", "", "", ""};
String statusLines[4] = {"", "", "", ""};

const char *DEMO_CARDS[] = {"01:02:03:04", "11:22:33:44", "AA:BB:CC:DD"};
int demoCardIdx = 0;
String lastCmdId = "";  // chong chay lai khi broker gui trung lenh mo cua

// ---- Loai cham cong, doi bang phim B: tu dong / vao ca / ket thuc ca ----
const char *KIND_CODES[] = {"AUTO", "IN", "OUT"};
const char *KIND_NAMES[] = {"TU DONG", "VAO CA", "KET THUC CA"};
int kindIdx = 0;

// ---- In dung 20 ky tu khong xoa toan man de tranh nhap nhay ----
void writeLine20(LiquidCrystal_I2C &lcd, String cache[4], int row, const String &txt) {
  char buf[21];
  int len = txt.length();
  for (int i = 0; i < 20; i++) {
    buf[i] = (i < len) ? txt[i] : ' ';
  }
  buf[20] = '\0';
  String s(buf);
  if (cache[row] == s) return;
  cache[row] = s;
  lcd.setCursor(0, row);
  lcd.print(buf);
}

void drawMain(const String &l0, const String &l1, const String &l2, const String &l3) {
  writeLine20(lcdMain, mainLines, 0, l0);
  writeLine20(lcdMain, mainLines, 1, l1);
  writeLine20(lcdMain, mainLines, 2, l2);
  writeLine20(lcdMain, mainLines, 3, l3);
}

void drawStatus() {
  String l0 = String("TRAM: ") + STATION_ID;
  String l1 = String("WIFI:") + (WiFi.status() == WL_CONNECTED ? "OK  " : "WAIT") +
              " MQTT:" + (mqtt.connected() ? "ON" : "--");
  String l2 = String("OK:") + okCount + "  TU CHOI:" + denyCount;
  String doorStr = (digitalRead(PIN_RELAY) == HIGH) ? "MO" : (lastDoor == 1 ? "MO!" : "DONG");
  String l3 = String("CUA:") + doorStr + "  NGUON:" + lastSource;
  writeLine20(lcdStatus, statusLines, 0, l0);
  writeLine20(lcdStatus, statusLines, 1, l1);
  writeLine20(lcdStatus, statusLines, 2, l2);
  writeLine20(lcdStatus, statusLines, 3, l3);
}

void drawReady() {
  uiState = ST_READY;
  drawMain(
    "SAN SANG CHAM CONG",
    String("[B] ") + KIND_NAMES[kindIdx],
    "Quet the / Nhin cam",
    "[C]Camera [D]The mau"
  );
  drawStatus();
}

// ---- Bao trang thai tram: server dung de biet tram con ket noi, cua va khoa dang the nao ----
void publishStatus() {
  if (!mqtt.connected()) return;
  String t = String("faceattend/") + TOPIC_ID + "/status";
  String p = String("{\"online\":true,\"station\":\"") + STATION_ID +
             "\",\"door\":" + (digitalRead(PIN_DOOR) == HIGH ? 1 : 0) +
             ",\"relay\":" + (digitalRead(PIN_RELAY) == HIGH ? 1 : 0) + "}";
  mqtt.publish(t.c_str(), p.c_str());
}

void beep(int ms, int freq = 1800) {
  tone(PIN_BUZZER, freq, ms);
}

// ---- Canh cua (servo): mo khi khoa dang mo hoac cong tac cua bao cua mo (ke ca bi cay) ----
// Dung thang LEDC kenh 6 (timer rieng) de khong dung chung tan so voi tone() cua coi.
#define SERVO_LEDC_CH 6

void servoBegin() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(PIN_SERVO, 50, 16, SERVO_LEDC_CH);
#else
  ledcSetup(SERVO_LEDC_CH, 50, 16);
  ledcAttachPin(PIN_SERVO, SERVO_LEDC_CH);
#endif
}

void updateDoorServo() {
  bool open = digitalRead(PIN_RELAY) == HIGH || digitalRead(PIN_DOOR) == HIGH;
  int angle = open ? 0 : 90;
  if (angle == doorAngle) return;
  doorAngle = angle;
  uint32_t us = 544 + (uint32_t)angle * (2400 - 544) / 180;  // do rong xung 544-2400 us
  uint32_t duty = us * 65536UL / 20000;                      // chu ky 20 ms, 16 bit
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PIN_SERVO, duty);
#else
  ledcWrite(SERVO_LEDC_CH, duty);
#endif
}

void unlockDoor(unsigned long ms) {
  digitalWrite(PIN_RELAY, HIGH);
  updateDoorServo();
  unlockUntil = millis() + ms;
  drawStatus();
}

// ---- Đóng gói header 16 byte att_codec (CRC-16/CCITT-FALSE) ----
static uint16_t att_crc16(const uint8_t *d, size_t n) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < n; i++) {
    crc ^= (uint16_t)d[i] << 8;
    for (int b = 0; b < 8; b++) crc = (crc & 0x8000) ? ((crc << 1) ^ 0x1021) : (crc << 1);
  }
  return crc;
}

static void att_pack_header(uint8_t out[16], uint16_t dev, uint32_t ts, uint32_t len, uint8_t flags) {
  out[0] = 0x46; out[1] = 0x41; out[2] = 1; out[3] = flags;
  out[4] = dev & 0xFF; out[5] = dev >> 8;
  for (int i = 0; i < 4; i++) out[6 + i] = (ts >> (8 * i)) & 0xFF;
  for (int i = 0; i < 4; i++) out[10 + i] = (len >> (8 * i)) & 0xFF;
  uint16_t crc = att_crc16(out, 14);
  out[14] = crc & 0xFF; out[15] = crc >> 8;
}

void publishScan(const String &uid, const String &pin = "") {
  StaticJsonDocument<192> doc;
  doc["uid"] = uid;
  if (pin.length()) doc["pin"] = pin;
  doc["kind"] = KIND_CODES[kindIdx];
  String out;
  serializeJson(doc, out);
  String t = String("faceattend/") + TOPIC_ID + "/station/" + STATION_ID + "/scan";
  mqtt.publish(t.c_str(), out.c_str());
  uiState = ST_WAIT_REPLY;
  waitReplySince = millis();
  lastSource = "RFID";
  drawMain(
    String("THE: ") + uid,
    "DANG KIEM TRA...",
    String("Tram: ") + STATION_ID,
    "Cho phan hoi server"
  );
  drawStatus();
}

void triggerCameraCapture() {
  if (!mqtt.connected()) return;
  if (millis() - lastCamMs < 2500) return;
  lastCamMs = millis();

  digitalWrite(PIN_FLASH, HIGH);
  flashLedUntil = millis() + 90;

  uint8_t hdr[16];
  att_pack_header(hdr, CAM_DEVICE_ID, (uint32_t)(millis() / 1000), 0, 0x01);
  char hex[33];
  for (int i = 0; i < 16; i++) sprintf(hex + i * 2, "%02x", hdr[i]);
  hex[32] = 0;

  String t = String("faceattend/") + TOPIC_ID + "/trigger";
  String p = String("{\"packet\":\"") + hex + "\",\"source\":\"webcam\",\"kind\":\"" +
             KIND_CODES[kindIdx] + "\"}";
  mqtt.publish(t.c_str(), p.c_str());
  lastSource = "CAM";
  drawMain(
    "CHUP CAMERA AI...",
    "Dang gui anh ve may",
    "chup + chong gia mao",
    "Vui long doi ket qua"
  );
  uiState = ST_WAIT_REPLY;
  waitReplySince = millis();
  drawStatus();
  Serial.printf("Trigger Camera AI: %s\n", hex);
}

void applyDisplayResult(const String &decision, const String &src, String lines[4], unsigned long unlockMs) {
  lastSource = src.length() ? src : "SYS";
  lastDisplayMs = millis();

  if (decision == "GRANTED") {
    okCount++;
    kindIdx = 0;  // ve TU DONG de nguoi sau khong bi ghi nham ve som
    beep(120, 2200);
    if (unlockMs > 0) unlockDoor(unlockMs);
    drawMain(
      lines[0].length() ? lines[0] : "CHAM CONG HOP LE",
      lines[1],
      lines[2],
      lines[3]
    );
    uiState = ST_RESULT;
    showResultUntil = millis() + 6000;
  } else if (decision == "INFO") {
    beep(80, 1400);
    drawMain(
      lines[0].length() ? lines[0] : "THONG BAO CA LAM",
      lines[1],
      lines[2],
      lines[3]
    );
    uiState = ST_RESULT;
    showResultUntil = millis() + 5000;
  } else if (decision == "ALARM") {
    denyCount++;
    digitalWrite(PIN_ALARM_LED, HIGH);
    alarmLedUntil = millis() + 900;
    beep(600, 2600);
    drawMain(
      "! CANH BAO AN NINH !",
      lines[0],
      lines[1],
      "Dong cua lai ngay!"
    );
    uiState = ST_DOOR_ALARM;
    showResultUntil = millis() + 6000;
  } else {
    denyCount++;
    digitalWrite(PIN_ALARM_LED, HIGH);
    alarmLedUntil = millis() + 500;
    beep(380, 650);
    drawMain(
      lines[0].length() ? lines[0] : "CHAM CA KHONG DUOC",
      lines[1],
      lines[2],
      lines[3]
    );
    uiState = ST_RESULT;
    showResultUntil = millis() + 5500;
  }
  drawStatus();
}

// Lenh mo cua co kem danh sach tram: chi tram co ten moi duoc mo. Khong kem thi la thong bao chung.
bool forThisStation(JsonArray stations) {
  if (stations.isNull()) return true;
  for (JsonVariant v : stations) {
    if (String(v | "") == STATION_ID) return true;
  }
  return false;
}

void handleMqttMessage(char *topic, byte *payload, unsigned int len) {
  StaticJsonDocument<768> doc;
  if (deserializeJson(doc, payload, len)) return;
  String tp(topic);

  // 1. Kenh dong bo 2 chieu chung (Web Kiosk Face AI / Desktop / ESP32-CAM)
  if (tp.endsWith("/display")) {
    pendingSince = 0;  // da co ket qua day du, bo ban du phong tu /result (tranh dem va bao 2 lan)
    if (!forThisStation(doc["stations"].as<JsonArray>())) {
      lastDisplayMs = millis();
      if (uiState == ST_WAIT_REPLY) drawReady();
      return;
    }
    String dec = doc["decision"] | "INFO";
    String src = doc["source"] | "FACE";
    String ls[4] = {"", "", "", ""};
    JsonArray arr = doc["lines"];
    for (int i = 0; i < 4 && i < (int)arr.size(); i++) {
      ls[i] = arr[i].as<const char *>();
    }
    unsigned long ul = doc["unlock_ms"] | 0;
    applyDisplayResult(dec, src, ls, ul);
    return;
  }

  // 2. Ket qua fallback tu kenh Camera /trigger cu
  if (tp.endsWith("/result")) {
    if (millis() - lastDisplayMs < 1500) return;  // Tranh ghi de su kien /display vua toi
    if (!forThisStation(doc["stations"].as<JsonArray>())) return;
    const char *led = doc["led"] | "red";
    const char *st = doc["status"] | "";
    const char *code = doc["code"] | "";
    // LED xanh = nhan ra khuon mat; chi mo khoa khi server cho phep (unlock_ms > 0)
    unsigned long ul = doc["unlock_ms"] | 0;
    bool known = String(led) == "green";
    bool granted = known && ul > 0;
    // /result thuong toi truoc /display cua cung mot luot. Giu lai, chi dung khi /display khong toi.
    pendingLines[0] = String(code[0] ? code : "CHUA RO") + " [CAM]";
    pendingLines[1] = String("TT: ") + st;
    pendingLines[2] = granted ? "HOP LE - MO CUA" : (known ? "KHONG MO CUA" : "TU CHOI / CHONG GIA");
    pendingLines[3] = "";
    pendingDecision = granted ? "GRANTED" : (known ? "INFO" : "DENIED");
    pendingUnlock = granted ? ul : 0;
    pendingSince = millis();
    return;
  }

  // 3. Lenh mo cua tu xa (/station/<id>/cmd) tu Desktop / App, chi nhan lenh cua dung tram nay
  if (tp.endsWith("/cmd")) {
    String stBase = String("faceattend/") + TOPIC_ID + "/station/" + STATION_ID;
    if (tp != stBase + "/cmd") return;
    // Chep ra String truoc khi publish: PubSubClient dung chung bo dem nhan va gui
    String cmdId = doc["id"] | "";
    String cmd = doc["cmd"] | "";
    if (!cmdId.length()) return;
    unsigned long ms = doc["unlock_ms"] | 0;
    bool ok = (cmd == "unlock" && ms > 0 && ms <= 10000);
    if (ok && cmdId != lastCmdId) {
      lastCmdId = cmdId;
      String ls[4] = {"", "", "", ""};
      JsonArray arr = doc["lines"];
      for (int i = 0; i < 4 && i < (int)arr.size(); i++) {
        ls[i] = arr[i].as<const char *>();
      }
      applyDisplayResult("GRANTED", "XA", ls, ms);
    }
    String ack = String("{\"id\":\"") + cmdId + "\",\"ok\":" + (ok ? "true" : "false") + "}";
    mqtt.publish((stBase + "/ack").c_str(), ack.c_str());
    publishStatus();
    return;
  }

  // 4. Phan hoi tu tram RFID (/station/<id>/reply)
  String expected = String("faceattend/") + TOPIC_ID + "/station/" + STATION_ID + "/reply";
  if (tp != expected) return;

  String dec = doc["decision"] | "ERROR";
  String ls[4] = {"", "", "", ""};
  JsonArray arr = doc["lines"];
  for (int i = 0; i < 4 && i < (int)arr.size(); i++) {
    ls[i] = arr[i].as<const char *>();
  }

  if (dec == "NEED_PIN") {
    pinBuf = "";
    uiState = ST_PIN;
    drawMain(
      ls[0].length() ? ls[0] : curUid,
      "NHAP MA PIN ROI #",
      "PIN: ",
      "[*] Xoa   [#] Gui"
    );
    beep(60, 1600);
    drawStatus();
  } else {
    applyDisplayResult(dec, "RFID", ls, doc["unlock_ms"] | 0);
  }
}

void ensureMqtt() {
  if (WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
  // Mat broker: chi thu lai moi 5 giay de loop khong bi ket (relay van dong dung gio)
  if (lastMqttTry && millis() - lastMqttTry < 5000) return;
  lastMqttTry = millis();
  String cid = String("fa-dual-") + String((uint32_t)ESP.getEfuseMac(), HEX);
  if (mqtt.connect(cid.c_str())) {
    lastDoor = -1;  // gui lai trang thai cua sau khi noi lai
    String base = String("faceattend/") + TOPIC_ID;
    mqtt.subscribe((base + "/display").c_str(), 1);
    mqtt.subscribe((base + "/result").c_str(), 1);
    mqtt.subscribe((base + "/station/" + STATION_ID + "/reply").c_str(), 1);
    mqtt.subscribe((base + "/station/" + STATION_ID + "/cmd").c_str(), 1);
    publishStatus();
    Serial.printf("MQTT OK, topic %s/display & %s/station/%s\n",
                  base.c_str(), base.c_str(), STATION_ID);
    drawStatus();
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_RELAY, OUTPUT);     digitalWrite(PIN_RELAY, LOW);
  pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_FLASH, OUTPUT);     digitalWrite(PIN_FLASH, LOW);
  pinMode(PIN_ALARM_LED, OUTPUT); digitalWrite(PIN_ALARM_LED, LOW);
  pinMode(PIN_DOOR, INPUT);
  pinMode(PIN_PIR, INPUT);
  servoBegin();
  updateDoorServo();

  Wire.begin(PIN_SDA, PIN_SCL);
  lcdMain.init();   lcdMain.backlight();
  lcdStatus.init(); lcdStatus.backlight();

  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_RC522_SS);
  rfid.PCD_Init();

  drawMain("KHOI DONG HE THONG", "FaceAttend-IoT v2", "Dang ket noi WiFi...", "Dual LCD 20x4 I2C");
  drawStatus();

  WiFi.begin("Wokwi-GUEST", "", 6);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
  Serial.println(WiFi.status() == WL_CONNECTED ? ("WiFi OK " + WiFi.localIP().toString()) : "WiFi FAILED");

  mqtt.setServer(MQTT_HOST, 1883);
  mqtt.setBufferSize(1024);
  mqtt.setKeepAlive(60);
  mqtt.setSocketTimeout(4);
  mqtt.setCallback(handleMqttMessage);
  ensureMqtt();
  drawReady();
}

void loop() {
  ensureMqtt();
  mqtt.loop();
  unsigned long now = millis();

  if (unlockUntil && now > unlockUntil) {
    digitalWrite(PIN_RELAY, LOW);
    updateDoorServo();
    unlockUntil = 0;
    drawStatus();
    publishStatus();
  }
  if (alarmLedUntil && now > alarmLedUntil) {
    digitalWrite(PIN_ALARM_LED, LOW);
    alarmLedUntil = 0;
  }
  if (flashLedUntil && now > flashLedUntil) {
    digitalWrite(PIN_FLASH, LOW);
    flashLedUntil = 0;
  }
  if (pendingSince && millis() - pendingSince > RESULT_WAIT_MS) {
    pendingSince = 0;
    applyDisplayResult(pendingDecision, "CAM", pendingLines, pendingUnlock);
  }
  if (uiState == ST_WAIT_REPLY && now - waitReplySince > 15000) {
    String errLs[4] = {"MAT KET NOI BRIDGE", "Khong nhan phan hoi", "Kiem tra server 8000", "va wokwi_bridge.py"};
    applyDisplayResult("ERROR", lastSource, errLs, 0);
  }
  if ((uiState == ST_RESULT || uiState == ST_DOOR_ALARM) && now > showResultUntil) {
    drawReady();
  }

  // ---- Cam bien chuyen dong PIR -> Chup Camera AI ----
  int pir = digitalRead(PIN_PIR);
  if (pir == HIGH && lastPir == LOW && uiState != ST_PIN) {
    triggerCameraCapture();
  }
  lastPir = pir;

  // ---- Cong tac cua -> Phat hien mo cua trai phep ----
  int door = digitalRead(PIN_DOOR);
  if (door != lastDoor) {
    lastDoor = door;
    String t = String("faceattend/") + TOPIC_ID + "/station/" + STATION_ID + "/door";
    mqtt.publish(t.c_str(), door ? "{\"open\":1}" : "{\"open\":0}");
    drawStatus();
  }

  updateDoorServo();

  // ---- Doc the RFID that ----
  if (rfid.PICC_IsNewCardPresent() && rfid.PICC_ReadCardSerial()) {
    String u = "";
    for (byte i = 0; i < rfid.uid.size; i++) {
      if (i) u += ":";
      if (rfid.uid.uidByte[i] < 0x10) u += "0";
      u += String(rfid.uid.uidByte[i], HEX);
    }
    u.toUpperCase();
    curUid = u;
    rfid.PICC_HaltA();
    rfid.PCD_StopCrypto1();
    publishScan(curUid);
  }

  // ---- Ban phim 4x4 ----
  char k = keypad.getKey();
  if (k) {
    if (uiState == ST_PIN) {
      if (k >= '0' && k <= '9' && pinBuf.length() < 8) {
        pinBuf += k;
        String masked = "PIN: ";
        for (unsigned int i = 0; i < pinBuf.length(); i++) masked += "*";
        writeLine20(lcdMain, mainLines, 2, masked);
        beep(35, 1900);
      } else if (k == '*') {
        pinBuf = "";
        writeLine20(lcdMain, mainLines, 2, "PIN: ");
      } else if (k == '#' && pinBuf.length() >= 4) {
        publishScan(curUid, pinBuf);
      }
    } else if (k == 'B') {
      kindIdx = (kindIdx + 1) % 3;
      beep(50, 1700);
      drawReady();
    } else if (k == 'C') {
      triggerCameraCapture();
    } else if (k == 'D') {
      curUid = DEMO_CARDS[demoCardIdx];
      demoCardIdx = (demoCardIdx + 1) % 3;
      publishScan(curUid);
    }
  }

  // ---- Heartbeat moi 15 giay ----
  if (mqtt.connected() && now - lastHb > 15000) {
    lastHb = now;
    publishStatus();
  }

  delay(5);  // nhuong CPU: Wokwi chay gan toc do that, phim va the van doc kip
}
