# sheng CN306 独立分区构建实验

这是面向小米平板 6S Pro 12 GB、国行 CN306 的 UniXNU 编译实验。目标是让 macOS 的存储驱动只在独立的 `macos` 分区查找系统卷，保留 Android 的 `userdata`。**尚未完成硬件验证。仓库没有刷机脚本，也没有分区表。**

## 支持范围

- 以 [UniXNU-sheng](https://github.com/UniXNU/UniXNU-sheng/tree/4cc1f37b9bced1ab70f0079b0ad212f45c7523c2) 和 [UniXNU](https://github.com/UniXNU/UniXNU/tree/e839161d2405ef2fcb4bea26ba72e6203aabc1bf) 为基础，使用 16 KiB 页、原生 Metal、210 GiB 的持久 Data 配置和默认跳过设置。使用上游 AppleKeyStoreState 25b0619。
- [ShengUfs](https://github.com/UniXNU/ShengUfs/tree/d9cdb02ce0f9a601224612cbbc791dc71c101801) 的分区查询要求同时存在独立的 `macos` 和 `userdata`。缺少目标分区时中止。存储探测与系统根卷使用相同目标。
- 代码中的容量参数是给构建工具的测试配置，不能直接用来操作任意设备。固件版本、扇区大小和备份都要单独核实。
- 构建成功只表示编译和打包完成。启动菜单、4 KiB 扇区的 EFI 系统分区、首次 Data 初始化、持久化及双向冷启动仍需分别检查。

## 复核编译流程

[工作流](.github/workflows/sheng-kernel-check.yml) 固定上游版本，并在修改文件前后检查 SHA-256。只有指定公开仓库主分支上的工作流文件变动会触发构建，使用 GitHub 标准 macOS 运行器，单个任务限时 90 分钟。不会通过外部拉取请求触发。

打包过程在运行器中生成全新的测试数据，使用独立的接收者公钥封装产物。只上传加密文件、密钥信封、登录信封及校验报告，保留一天。报告含版本与摘要。日志和加密产物对外可见。私钥不随源码分发。复用时请将仓库限定条件和接收者公钥替换为自己的值，并检查相关软件许可。不要把真实登录信息、私钥或设备备份提交到仓库。

## 来源

[NativeMetal](https://github.com/UniXNU/NativeMetal/tree/6e484f522ef620d1fa93a58a32f3f27ea054b43e) · [uefi-sheng](https://github.com/UniXNU/uefi-sheng/tree/f8cd5789f33614fabee0901fbb512b050efbaa58) · [社区分区选择方案](https://github.com/zrnzhk/sheng-macos-dualboot-build/blob/5baa54162ddb4dfe48cebacb5eccce421a3723d8/patches/apply_macos_part_patch.py) · [Sharky 启动菜单](https://github.com/zus12873/SharkyWoA-UEFI-sheng/tree/3658b49cc5c1bfda056a1dd170ee18f86b9bde8c)

工作流保留适用的上游版权声明和许可证。相关项目各自的许可证以对应的固定版本为准。
