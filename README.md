# sheng v1.1.0 · CN306 双系统构建

这是面向小米平板 6S Pro 12 GB、国行 CN306 的 UniXNU 编译实验。目标是让 macOS 的存储驱动只在独立的 `macos` 分区查找系统卷，保留 Android 的 `userdata`。**尚未完成硬件验证。仓库没有刷机脚本，也没有分区表。**

## 支持范围

- 以 [UniXNU-sheng v1.1.0](https://github.com/UniXNU/UniXNU-sheng/tree/f9d82c2b3be6e389939aa3fb9094ac328827cbf7) 和 [UniXNU](https://github.com/UniXNU/UniXNU/tree/45d3308c932cc32ee3b604900ed4e347a4ba59d1) 为基础，使用 16 KiB 页、原生 Metal、210 GiB 的持久 Data 配置和默认跳过设置。采用该版本指定的 AppleKeyStoreState、NativeMetal 和 NativeTouchID。钥匙串和指纹功能需实机核实。
- [ShengUfs](https://github.com/UniXNU/ShengUfs/tree/d9cdb02ce0f9a601224612cbbc791dc71c101801) 的分区查询要求同时存在独立的 `macos` 和 `userdata`。缺少目标分区时中止。存储探测与系统根卷使用相同目标。
- 代码中的容量参数是给构建工具的测试配置，不能直接用来操作任意设备。固件版本、扇区大小和备份都要单独核实。
- 构建成功只表示编译和打包完成。启动菜单、4 KiB 扇区的 EFI 系统分区、首次 Data 初始化、持久化及双向冷启动仍需分别检查。

## 本地收尾

工作流用上游初始管理员 `unixnu`，初始密码为公开默认值 `password`。首次进入桌面后请立即更改，并核实自动登录设置。已有系统的密码不会因为编译而改变。

每次创建全新 Data，适合规划全新安装。不要混用其他版本的数据模板、持久卷头或设备身份，也不要用本项目覆盖 Android 的 `userdata` 或原有双系统菜单。GitHub 的加密制品只是中间产物，解包后的 `payload.img` 按 512 字节扇区布局，不能直接用作 4 KiB ESP。

云端编译 Touch ID 服务。两份专有的原厂固件由机主在本地按[上游清单](https://github.com/UniXNU/UniXNU-sheng/blob/f9d82c2b3be6e389939aa3fb9094ac328827cbf7/firmware/fingerprint/manifest.json)核对，再按[上游格式](https://github.com/UniXNU/UniXNU/blob/45d3308c932cc32ee3b604900ed4e347a4ba59d1/scripts/addon-add-dir.py)加入本地成品。两份原厂文件不随仓库发布。

## 复核编译流程

[工作流](.github/workflows/sheng-kernel-check.yml) 固定上游版本，并在修改文件前后检查 SHA-256。只有指定公开仓库主分支上的工作流文件变动会触发构建，使用 GitHub 标准 macOS 运行器，单个任务限时 90 分钟。不会通过外部拉取请求触发。

打包过程在运行器中生成全新的测试数据，使用独立的接收者公钥封装产物。只上传加密文件、密钥信封、登录信封及校验报告，保留一天。报告含版本与摘要。日志和加密产物对外可见。私钥不随源码分发。复用时请将仓库限定条件和接收者公钥替换为自己的值，并检查相关软件许可。不要把真实登录信息、私钥或设备备份提交到仓库。

## 来源

[NativeMetal](https://github.com/UniXNU/NativeMetal/tree/19d7e705ad716b3659908a7bc2eb7536de0b65e0) · [uefi-sheng](https://github.com/UniXNU/uefi-sheng/tree/f8cd5789f33614fabee0901fbb512b050efbaa58) · [社区分区选择方案](https://github.com/zrnzhk/sheng-macos-dualboot-build/blob/5baa54162ddb4dfe48cebacb5eccce421a3723d8/patches/apply_macos_part_patch.py) · [Sharky 启动菜单](https://github.com/zus12873/SharkyWoA-UEFI-sheng/tree/3658b49cc5c1bfda056a1dd170ee18f86b9bde8c)

工作流保留适用的上游版权声明和许可证。相关项目各自的许可证以对应的固定版本为准。
