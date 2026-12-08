package com.bangbangagro.app;

import com.bangbangagro.app.plugins.BtSppPlugin;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(android.os.Bundle savedInstanceState) {
        // 经典蓝牙 SPP 插件（BT04A 直连）——必须在 super.onCreate 之前注册
        registerPlugin(BtSppPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
