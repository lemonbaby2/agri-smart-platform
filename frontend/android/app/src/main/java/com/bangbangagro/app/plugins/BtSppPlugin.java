package com.bangbangagro.app.plugins;

import android.Manifest;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothSocket;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.os.Build;
import android.util.Log;

import androidx.core.app.ActivityCompat;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.Charset;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;

/**
 * 经典蓝牙 SPP（RFCOMM）插件 —— 专门给压缩包里的 BT04A 用。
 *
 * 为什么必须原生写：
 *   BT04A 是 Bluetooth 2.1 + EDR 的 SPP 模块，走 RFCOMM；
 *   Web Bluetooth / @capacitor-community/bluetooth-le 只支持 BLE GATT，
 *   两者协议栈不互通，所以网页和 BLE 插件都连不上 BT04A。
 *
 * 帧格式（原厂固件 USER/main.c:603-610，GBK 编码、\r\n 结尾）：
 *   光照：123Lux\r\n
 *   温度：26C\r\n
 *   湿度：55%\r\n
 * 烧了 firmware/stm32_v2/ble_proto.c 之后还会多一行：
 *   S,123,26,55,1,1,0,0,0,0,100,40,20,50\n
 *
 * 下行命令（v2 固件才解析）：? / A / M / R / I / L[01] / F[01] / P[01] / H[01] / B[01] / Txxx,n
 */
@CapacitorPlugin(
    name = "BtSpp",
    permissions = {
        @Permission(alias = "bluetooth", strings = {
            Manifest.permission.BLUETOOTH_SCAN,
            Manifest.permission.BLUETOOTH_CONNECT,
            Manifest.permission.ACCESS_FINE_LOCATION
        })
    }
)
public class BtSppPlugin extends Plugin {
    private static final String TAG = "BtSpp";
    /** 标准 SPP UUID，BT04A / HC-05 / HC-06 都用它 */
    private static final UUID SPP_UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB");

    private BluetoothAdapter adapter;
    private BluetoothSocket socket;
    private InputStream in;
    private OutputStream out;
    private Thread readThread;
    private volatile boolean running = false;
    private String connectedAddress = "";
    private String connectedName = "";

    /** GBK：STM32 源码文件是 GBK，字符串字面量发出去就是 GBK 字节 */
    private static final Charset GBK = Charset.forName("GBK");

    // ---------------------------------------------------------------- 权限

    private boolean hasBtPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            return ActivityCompat.checkSelfPermission(getContext(), Manifest.permission.BLUETOOTH_CONNECT)
                    == PackageManager.PERMISSION_GRANTED;
        }
        return ActivityCompat.checkSelfPermission(getContext(), Manifest.permission.BLUETOOTH)
                == PackageManager.PERMISSION_GRANTED;
    }

    private BluetoothAdapter getAdapter() {
        if (adapter == null) {
            android.bluetooth.BluetoothManager m =
                    (android.bluetooth.BluetoothManager) getContext().getSystemService(Context.BLUETOOTH_SERVICE);
            adapter = m == null ? null : m.getAdapter();
        }
        return adapter;
    }

    // ---------------------------------------------------------------- 状态

    @PluginMethod
    public void isAvailable(PluginCall call) {
        BluetoothAdapter a = getAdapter();
        JSObject r = new JSObject();
        r.put("available", a != null);
        r.put("enabled", a != null && a.isEnabled());
        r.put("permission", hasBtPermission());
        r.put("classic", true);
        call.resolve(r);
    }

    /** 请求运行时权限（Android 12+ 的 BLUETOOTH_CONNECT / SCAN） */
    @PluginMethod
    public void requestPermission(PluginCall call) {
        if (hasBtPermission()) {
            call.resolve(new JSObject().put("granted", true));
            return;
        }
        requestPermissionForAlias("bluetooth", call, "permissionCallback");
    }

    private void permissionCallback(PluginCall call) {
        call.resolve(new JSObject().put("granted", hasBtPermission()));
    }

    /** 打开系统蓝牙设置页（用户没开蓝牙时引导） */
    @PluginMethod
    public void openSettings(PluginCall call) {
        try {
            getContext().startActivity(new Intent(android.provider.Settings.ACTION_BLUETOOTH_SETTINGS)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            call.resolve();
        } catch (Exception e) {
            call.reject("无法打开蓝牙设置: " + e.getMessage());
        }
    }

    /**
     * 列出已配对设备。BT04A 必须先在系统蓝牙设置里配对（PIN 通常 1234 或 0000），
     * Android 不允许 App 静默配对 SPP 设备，这一步必须人工做一次。
     */
    @PluginMethod
    public void listPaired(PluginCall call) {
        if (!hasBtPermission()) {
            call.reject("没有蓝牙权限，先调 requestPermission()");
            return;
        }
        BluetoothAdapter a = getAdapter();
        if (a == null || !a.isEnabled()) {
            call.reject("蓝牙未开启");
            return;
        }
        JSArray arr = new JSArray();
        try {
            Set<BluetoothDevice> bonded = a.getBondedDevices();
            for (BluetoothDevice d : bonded) {
                String name = d.getName() == null ? "(未知)" : d.getName();
                JSObject o = new JSObject();
                o.put("name", name);
                o.put("address", d.getAddress());
                // 粗判：BT04A / HC-05 / HC-06 / JDY 等常见 SPP 模块名
                String n = name.toUpperCase(Locale.US);
                o.put("likelySpp", n.contains("BT04") || n.contains("HC-0") || n.contains("HC-05")
                        || n.contains("HC-06") || n.contains("JDYZ") || n.contains("AGRI"));
                arr.put(o);
            }
        } catch (SecurityException e) {
            call.reject("系统拒绝读取已配对设备: " + e.getMessage());
            return;
        }
        JSObject r = new JSObject();
        r.put("devices", arr);
        call.resolve(r);
    }

    // ---------------------------------------------------------------- 连接

    @PluginMethod
    public void connect(PluginCall call) {
        String address = call.getString("address");
        if (address == null || address.isEmpty()) {
            call.reject("缺少 address 参数");
            return;
        }
        if (!hasBtPermission()) {
            call.reject("没有蓝牙权限，先调 requestPermission()");
            return;
        }
        BluetoothAdapter a = getAdapter();
        if (a == null || !a.isEnabled()) {
            call.reject("蓝牙未开启");
            return;
        }
        disconnectInternal(false);

        BluetoothDevice dev;
        try {
            dev = a.getRemoteDevice(address);
        } catch (IllegalArgumentException e) {
            call.reject("蓝牙地址格式错误: " + address);
            return;
        }

        try {
            socket = dev.createRfcommSocketToServiceRecord(SPP_UUID);
            // Android 有时抢先连了 GATT 导致 RFCOMM 失败，先取消发现
            a.cancelDiscovery();
            socket.connect();
            in = socket.getInputStream();
            out = socket.getOutputStream();
            connectedAddress = address;
            connectedName = dev.getName() == null ? address : dev.getName();
            running = true;
            startReadThread();

            JSObject r = new JSObject();
            r.put("address", connectedAddress);
            r.put("name", connectedName);
            call.resolve(r);
            notifyListeners("connected", r);
        } catch (IOException e) {
            String msg = e.getMessage() == null ? e.toString() : e.getMessage();
            disconnectInternal(false);
            call.reject("SPP 连接失败: " + msg
                    + "（请确认 BT04A 已开机、已配对、未被其它 App 占用）");
        } catch (SecurityException e) {
            call.reject("无权限连接该设备: " + e.getMessage());
        }
    }

    @PluginMethod
    public void disconnect(PluginCall call) {
        disconnectInternal(true);
        call.resolve(new JSObject().put("connected", false));
    }

    private void disconnectInternal(boolean emit) {
        running = false;
        try { if (socket != null) socket.close(); } catch (Exception ignored) {}
        try { if (in != null) in.close(); } catch (Exception ignored) {}
        try { if (out != null) out.close(); } catch (Exception ignored) {}
        socket = null; in = null; out = null;
        connectedAddress = "";
        if (emit) {
            notifyListeners("disconnected", new JSObject().put("reason", "manual"));
        }
    }

    @PluginMethod
    public void isConnected(PluginCall call) {
        call.resolve(new JSObject()
                .put("connected", running && socket != null && socket.isConnected())
                .put("address", connectedAddress)
                .put("name", connectedName));
    }

    // ---------------------------------------------------------------- 收发

    /** 写 ASCII 命令。v2 固件解析；原厂固件不解析（只会看到灯不变） */
    @PluginMethod
    public void send(PluginCall call) {
        String cmd = call.getString("cmd");
        if (cmd == null || cmd.isEmpty()) {
            call.reject("缺少 cmd 参数");
            return;
        }
        if (out == null || !running) {
            call.reject("尚未连接 BT04A");
            return;
        }
        // 指令必须是 ASCII + \n；原厂只认 \r\n，这里统一发 \n（v2 固件按 \n 判帧）
        String line = cmd.endsWith("\n") ? cmd : cmd + "\n";
        try {
            out.write(line.getBytes("US-ASCII"));
            out.flush();
            JSObject r = new JSObject();
            r.put("sent", line.trim());
            call.resolve(r);
            notifyListeners("log", new JSObject().put("tag", "SPP").put("text", "→ " + line.trim()));
        } catch (IOException e) {
            call.reject("发送失败: " + e.getMessage());
            disconnectInternal(true);
        }
    }

    /**
     * 读线程：按 \n 或 \r 切帧，逐帧回调给 JS。
     * 原厂一帧三行（光照/温度/湿度），每行 GBK；v2 多一行 S, 帧（ASCII）。
     */
    private void startReadThread() {
        readThread = new Thread(() -> {
            final int BUFSIZE = 4096;
            byte[] buf = new byte[BUFSIZE];
            StringBuilder sb = new StringBuilder();
            while (running && in != null) {
                try {
                    int n = in.read(buf);
                    if (n < 0) throw new IOException("对端关闭连接");
                    if (n == 0) continue;
                    for (int i = 0; i < n; i++) {
                        int b = buf[i] & 0xFF;
                        char c = (char) b;
                        if (c == '\n' || c == '\r') {
                            String line = sb.toString().trim();
                            sb.setLength(0);
                            if (!line.isEmpty()) pushLine(line);
                        } else {
                            sb.append(c);  // 先按单字节拼，pushLine 里统一按 GBK 解码
                        }
                    }
                } catch (IOException e) {
                    if (running) {
                        notifyListeners("disconnected",
                                new JSObject().put("reason", e.getMessage() == null ? "io" : e.getMessage()));
                    }
                    running = false;
                    break;
                }
            }
        }, "bt-spp-read");
        readThread.setDaemon(true);
        readThread.start();
    }

    /** 把单字节字符串还原成 GBK 字节再解码（中文帧），ASCII 帧原样 */
    private void pushLine(String line) {
        byte[] bytes = new byte[line.length()];
        for (int i = 0; i < line.length(); i++) bytes[i] = (byte) line.charAt(i);
        String text;
        try {
            text = new String(bytes, GBK);
        } catch (Exception e) {
            text = line;
        }
        JSObject r = new JSObject();
        r.put("line", text);
        r.put("address", connectedAddress);
        notifyListeners("data", r);
        Log.d(TAG, "SPP frame: " + text);
    }

    @Override
    protected void handleOnDestroy() {
        disconnectInternal(false);
        super.handleOnDestroy();
    }
}
