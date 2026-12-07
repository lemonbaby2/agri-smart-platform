/*
 * 帮帮农 · 大棚双通道网关（ESP32）
 * ============================================================================
 * 一块 ESP32 同时干两件事，这就是「网页能连」+「真正远程」的落地点：
 *
 *   1) BLE GATT（近场）：Chrome 的 Web Bluetooth 直接连，人在棚里时用
 *      → 走 Nordic UART Service (NUS)，网页端零配对、点一下就通
 *   2) WiFi 上行（远程）：板子自己在农场联网，POST 到网站后端
 *      → 人在城里打开网页看的就是这条，跟蓝牙有没有连无关
 *
 * 与 STM32 的连接（**必须交叉**）：
 *      STM32 PA2 (USART2_TX) ────► ESP32 GPIO16 (RX2)
 *      STM32 PA3 (USART2_RX) ◄──── ESP32 GPIO17 (TX2)
 *      GND ─────────────────────── GND   ← 共地，不共地必乱码
 *      两边都是 3.3V，不需要电平转换
 *
 * 编译：Arduino IDE，板子选 "ESP32 Dev Module"
 *       库只需内置的 WiFi / HTTPClient / BLEDevice（无需装第三方库）
 * ============================================================================
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

/* ======================= 你需要改这里 ======================= */
const char *WIFI_SSID = "你的WiFi名";
const char *WIFI_PASS = "你的WiFi密码";

/* 网站后端地址。
 *   本地开发（Flask 版）：http://192.168.1.x:18080
 *   安装包本地版（Java）：http://192.168.1.x:9090
 *   PowerShell 查本机 IP：ipconfig | findstr IPv4
 */
const char *API_BASE = "http://192.168.1.71:18080";
const char *DEVICE_NAME = "1号大棚";     /* 网页上显示的名字 */

/* 设备密钥：后端设了环境变量 AGRI_GATEWAY_KEY 时，这里必须填一样，
 * 否则上报会被 401 拒掉。本地不设就留空字符串。 */
const char *DEVICE_KEY = "";

/* 想让这块板子当「经典蓝牙主端」去连 BT04A，把下面改成 1（见 README） */
#define USE_CLASSIC_BT_TO_BT04A 0
/* ========================================================== */

/* STM32 串口：9600 8N1，与板端 USART2 完全一致 */
#define STM32_BAUD   9600
#define PIN_RX2      16
#define PIN_TX2      17

/* Nordic UART Service —— Web Bluetooth 通用性最好的一套 UUID */
#define NUS_SERVICE  "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
#define NUS_RX_CHAR  "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"  /* 网页 → 板 */
#define NUS_TX_CHAR  "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"  /* 板 → 网页 */

BLEServer         *pServer      = nullptr;
BLECharacteristic *pTxChar     = nullptr;   /* notify 用 */
BLECharacteristic *pRxChar     = nullptr;   /* write 用 */
bool  bleConnected = false;
String deviceId;                            /* AGRI-GH-xxxxxx */

/* 上行节流：STM32 约 1.5–3 s 一帧，这里不做额外合并，收到即转 */
unsigned long lastPollCmd  = 0;
const unsigned long POLL_INTERVAL = 2000;   /* 每 2 s 拉一次待执行命令 */

String rxLine;                              /* STM32 行缓冲 */

/* ---------- 工具：MAC 末 6 位当设备号 ---------- */
String buildDeviceId() {
  uint8_t mac[6];
  WiFi.macAddress(mac);
  char buf[32];
  snprintf(buf, sizeof(buf), "GH-%02X%02X%02X", mac[3], mac[4], mac[5]);
  return String(buf);
}

/* ---------- BLE 连接回调 ---------- */
class ServerCB : public BLEServerCallbacks {
  void onConnect(BLEServer *s) override {
    bleConnected = true;
    Serial.println("[BLE] 网页已连接");
  }
  void onDisconnect(BLEServer *s) override {
    bleConnected = false;
    Serial.println("[BLE] 断开，重新广播");
    /* 断线后必须重新 startAdvertising，否则网页再也搜不到 */
    s->startAdvertising();
  }
};

/* ---------- BLE 写入回调：网页发的命令直接转给 STM32 ---------- */
class RxCB : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic *c) override {
    String v = c->getValue().c_str();
    if (v.length() == 0) return;
    Serial.printf("[BLE<-] %s\n", v.c_str());
    /* 补齐换行：v2 协议靠 \n 判帧，网页少发一个换行就永远不执行 */
    Serial2.print(v);
    if (!v.endsWith("\n")) Serial2.print('\n');
  }
};

/* ---------- 解析 STM32 的 S 帧，转成后端要的 JSON ---------- */
String sFrameToJson(const String &line) {
  /* S,lux,temp,humi,mode,led,fan,pump,jdq,beep,tlux,tup,tlo,thumi */
  int idx[14];
  int n = 0;
  idx[n++] = 1;                       /* 跳过 'S' */
  for (int i = 1; i < (int)line.length() && n < 14; i++)
    if (line[i] == ',') idx[n++] = i + 1;
  if (n < 14) return "";

  auto field = [&](int k) -> long {
    return line.substring(idx[k], (k + 1 < 14 ? idx[k + 1] - 1 : line.length())).toInt();
  };

  long lux = field(1), temp = field(2), humi = field(3), mode = field(4);
  long led = field(5), fan = field(6), pump = field(7), jdq = field(8), beep = field(9);
  long tlux = field(10), tup = field(11), tlo = field(12), thumi = field(13);

  char js[320];
  snprintf(js, sizeof(js),
    "{\"deviceId\":\"%s\",\"deviceName\":\"%s\",\"plotCode\":\"A1\","
    "\"temperature\":%ld,\"humidity\":%ld,\"lux\":%ld,\"mode\":%ld,"
    "\"led\":%ld,\"fan\":%ld,\"pump\":%ld,\"jdq\":%ld,\"beep\":%ld,"
    "\"thLux\":%ld,\"thTempUp\":%ld,\"thTempLo\":%ld,\"thHumi\":%ld,"
    "\"raw\":\"%s\",\"source\":\"esp32-gateway\",\"transport\":\"%s\"}",
    deviceId.c_str(), DEVICE_NAME,
    temp, humi, lux, mode, led, fan, pump, jdq, beep,
    tlux, tup, tlo, thumi,
    line.c_str(), bleConnected ? "ble+wifi" : "wifi");
  return String(js);
}

/* ---------- HTTP 上报 ---------- */
void postTelemetry(const String &json) {
  if (WiFi.status() != WL_CONNECTED) return;
  HTTPClient http;
  http.setTimeout(4000);
  http.begin(String(API_BASE) + "/ble-field/telemetry");
  http.addHeader("Content-Type", "application/json");
  if (strlen(DEVICE_KEY) > 0) http.addHeader("X-Device-Key", DEVICE_KEY);
  int code = http.POST(json);
  if (code != 200) Serial.printf("[HTTP] 上报 %d\n", code);
  http.end();
}

/* ---------- 拉取下行命令 ---------- */
void pollCommand() {
  if (WiFi.status() != WL_CONNECTED) return;
  HTTPClient http;
  http.setTimeout(4000);
  http.begin(String(API_BASE) + "/ble-field/command?deviceId=" + deviceId);
  if (strlen(DEVICE_KEY) > 0) http.addHeader("X-Device-Key", DEVICE_KEY);
  int code = http.GET();
  if (code == 200) {
    String body = http.getString();
    /* 后端返 {"cmd":"L1","id":7} 或 {"cmd":null}；这里做极简取值，不引 JSON 库 */
    int k = body.indexOf("\"cmd\":\"");
    if (k >= 0) {
      int s = k + 7;
      int e = body.indexOf('"', s);
      String cmd = body.substring(s, e);
      if (cmd.length() > 0 && cmd != "null") {
        Serial.printf("[CMD<-] %s\n", cmd.c_str());
        Serial2.print(cmd + "\n");
        if (pTxChar) pTxChar->setValue(("OK," + cmd).c_str());
        if (pTxChar) pTxChar->notify();
      }
    }
  }
  http.end();
}

/* ---------- 读 STM32 一行 ---------- */
void readStm32() {
  while (Serial2.available()) {
    char ch = (char)Serial2.read();
    if (ch == '\n') {
      if (rxLine.length() > 0) {
        Serial.printf("[STM32] %s\n", rxLine.c_str());

        /* 原样推给 BLE（网页本地模式用这个） */
        if (bleConnected && pTxChar) {
          pTxChar->setValue(rxLine.c_str());
          pTxChar->notify();
        }

        /* S 帧同时上报后端（远程模式用这个） */
        if (rxLine.startsWith("S,")) {
          String js = sFrameToJson(rxLine);
          if (js.length()) postTelemetry(js);
        }
      }
      rxLine = "";
    } else if (ch != '\r') {
      if (rxLine.length() < 200) rxLine += ch;
      else rxLine = "";
    }
  }
}

void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println("\n[BOOT] 帮帮农 大棚双通道网关");

  Serial2.begin(STM32_BAUD, SERIAL_8N1, PIN_RX2, PIN_TX2);
  Serial.println("[UART] Serial2 9600 8N1, RX=16 TX=17");

  /* WiFi */
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.printf("[WiFi] 连接 %s", WIFI_SSID);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("[WiFi] OK   IP=%s\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println("[WiFi] 失败，远程通道不可用，BLE 仍工作");
  }

  deviceId = buildDeviceId();
  Serial.printf("[ID] %s\n", deviceId.c_str());

  /* BLE */
  BLEDevice::init(String("AGRI-" + deviceId).c_str());
  pServer = BLEDevice::createServer();
  pServer->setCallbacks(new ServerCB());

  BLEService *svc = pServer->createService(NUS_SERVICE);

  pTxChar = svc->createCharacteristic(NUS_TX_CHAR, BLECharacteristic::PROPERTY_NOTIFY);
  pTxChar->addDescriptor(new BLE2902());

  pRxChar = svc->createCharacteristic(
      NUS_RX_CHAR,
      BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR);
  pRxChar->setCallbacks(new RxCB());

  svc->start();

  BLEAdvertising *adv = BLEDevice::getAdvertising();
  adv->addServiceUUID(NUS_SERVICE);
  adv->setScanResponse(true);
  adv->setMinPreferred(0x06);
  adv->setMinPreferred(0x12);
  BLEDevice::startAdvertising();

  Serial.printf("[BLE] 广播名 AGRI-%s\n", deviceId.c_str());

  /* 问候一次，确认 STM32 在线 */
  Serial2.print("?\n");
}

void loop() {
  readStm32();

  if (millis() - lastPollCmd > POLL_INTERVAL) {
    lastPollCmd = millis();
    pollCommand();
  }

  /* WiFi 掉线重连：农场信号差，这是常态，别让它一掉就永久失联 */
  static unsigned long lastWifiCheck = 0;
  if (millis() - lastWifiCheck > 15000) {
    lastWifiCheck = millis();
    if (WiFi.status() != WL_CONNECTED) {
      Serial.println("[WiFi] 重连…");
      WiFi.disconnect();
      WiFi.begin(WIFI_SSID, WIFI_PASS);
    }
  }

  delay(5);
}
