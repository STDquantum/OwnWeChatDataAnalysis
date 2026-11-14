# Windows 本地原生运行时：有效期兼容

详细调查、实验过程和复现步骤见 [Windows 原生组件 45 天限制：调查、实验与实现记录](windows-native-validity-investigation.md)。

此兼容路径只识别 `wcda-41456191363-1-windows-native` 及两份 SHA-256 固定的 Windows source-public 二进制。仅源码运行模式启用；不修改 DLL、EXE、签名或原清单。其他版本和打包应用保持原有行为。

启动时，在当前 Python 进程加载的 client 和所创建的 broker 进程内调整有效期，并使用 64 位时间字段，保留组件原有身份检查。普通数据库读取与 WES2 导出仍使用组件原本的本地能力；这不是对其他授权功能的保证。后台不再为这些已授予的本地功能安排在线租约刷新。

每次启动重新设置约 68 年的有效窗口。如果一个进程连续运行超过该窗口，需要重启；并非任意原生版本都兼容。由于涉及固定指令地址，升级或替换组件后哈希不匹配时不会套用此兼容路径。

在 Windows 上可用 `python tools/smoke_native_core_local_runtime.py --future` 或 `--future-2040` 进行隔离验证：复制原始运行时，在测试进程内模拟原清单到期之后的时间，创建合成明文及加密数据库，检查查询与 WES2 签封，并确认复制的组件文件未变。测试不改系统时间，也不读取真实微信数据库。该测试需要已安装项目依赖和本机 `output/source-native-runtime` 文件。
