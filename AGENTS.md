# 本仓库的 Git 提交身份

每次创建提交（含 Phase C、合并及修改上次提交）都要显式传入已核实的仓库所有者身份。作者和提交者均使用 `SkyWalkerAMD <98302729+SkyWalkerAMD@users.noreply.github.com>`。提交信息不得包含任何 `Co-authored-by:` 行。

```powershell
git -c user.name=SkyWalkerAMD -c user.email=98302729+SkyWalkerAMD@users.noreply.github.com commit -m "..."
```

在本仓库的工作副本启用提交钩子，并在发布前核验整个分支的身份。命令见[发布政策](docs/REPO_RELEASE_POLICY.md#git-提交身份)。
