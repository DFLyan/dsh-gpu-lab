# GPU Lab 0.1.0 发布与投稿

## 1. 公开仓库

以 DFLyan 登录 GitHub，创建空的公开仓库 `DFLyan/dsh-gpu-lab`，不要初始化 README。添加 `dsh-plugin` topic。上传源码包解压后的**内容**，确保仓库根目录可见 `package.json`、`cordis.patch.yml` 和 `LICENSE`。不上传自己的配置、实验记录、数据库或本机 DSH 目录。也可以在核对本地 Git 历史、作者资料和目标仓库后运行：

```sh
git push -u origin main
```

仅对已经配置了正确 origin 且有提交的本地仓库使用上面的命令。建议在 GitHub Release 标记 `v0.1.0` 并附加 `dsh-gpu-lab-0.1.0.tgz`。安装前在独立 DSH 环境检查五个视图；如需截图，先切换到示例模式并裁去个人侧栏。不要上传真实任务截图。

## 2. 可选 npm 分发

发布不是投稿前提。确认 npm 包名仍可用、发布者有权分发、仓库地址正确，在源码目录执行 `npm test` 和 `npm pack --dry-run --ignore-scripts`。在自己的终端登录 npm，检查 `npm whoami --registry=https://registry.npmjs.org`，确认后再执行 `npm publish ./dsh-gpu-lab-0.1.0.tgz --access public --registry=https://registry.npmjs.org`（先把已验证的包放在当前目录）。不要把凭据提交到仓库或发到聊天中。

## 3. 社区目录

仓库创建满一天后核对[最新贡献指南](https://github.com/awesome-dsh-plugin/awesome-dsh-plugin/blob/main/contributing.md)。向该目录提交 PR，只新增 `data/plugins/DFLyan__dsh-gpu-lab.yml`，内容来自本目录同名文件。不要在目录仓库提交插件源码、安装包或修改自动生成的 README。

PR 标题：`Add DFLyan/dsh-gpu-lab — GPU monitoring and shared experiment plans`

说明草稿：

> GPU Lab adds a DSH Web sidebar for NVIDIA GPU monitoring on Linux and a gpu_lab tool for shared plans and advisory reservations. Local-only by default. Remote monitoring requires explicitly configured SSH aliases and runs a Python probe via stdin. Training logs are opt-in. It never launches or stops training jobs. The plugin uses local SQLite storage and has no npm dependencies or install hooks.

如实填写上游 PR 模板。CI 通过和维护者合并后再检查市场索引；公开仓库、npm 发布和最终收录是不同状态。
