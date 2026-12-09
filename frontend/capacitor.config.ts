import type { CapacitorConfig } from '@capacitor/cli'

const config: CapacitorConfig = {
  appId: 'com.bangbangagro.app',
  appName: '帮帮农',
  // 必须与 vite.config.js 的 mode=capacitor 输出目录一致，否则 APK 会打进旧前端
  webDir: 'dist-app',
  // 中文界面 + 关闭缩放，避免表格页面被双指放大后错位
  android: {
    allowMixedContent: true,
    backgroundColor: '#F5F7FA',
    webContentsDebuggingEnabled: true
  },
  ios: {
    contentInset: 'always',
    backgroundColor: '#F5F7FA'
  },
  plugins: {
    BluetoothLe: {
      // 系统弹窗里的文案（安卓 12+ 会弹「附近设备」权限）
      displayStrings: {
        scanning: '正在扫描附近的蓝牙设备…',
        cancel: '取消',
        availableDevices: '可用设备',
        noDeviceFound: '没有找到设备，请确认传感器已开机并在 10 米内'
      }
    }
  }
}

export default config
