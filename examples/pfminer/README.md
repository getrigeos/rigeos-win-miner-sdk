# Example: pfminer

pfminer is the official Pearl Fortune miner. Its wrapper repository [getrigeos/pfminer-rigeos-win-release](https://github.com/getrigeos/pfminer-rigeos-win-release) follows this SDK exactly and is the reference to copy from.

| Item | Value |
| --- | --- |
| Official source | [pearlfortune/pearl-miner](https://github.com/pearlfortune/pearl-miner/releases) |
| Official asset | `miner-windows-v2.4.3.zip`, SHA-256 `66175a802f308e095b64d9975068f4a9e7b1d4941647f7c70183fcb28ff8a1a8` |
| Miner inside it | `pearlfortune/miner.exe`, SHA-256 `cb28b6da97fc762aa62c54ea876217e136dcd2f3278157a6ebf02f4dc7ecf086` |
| Wrapper release | [v2.4.3](https://github.com/getrigeos/pfminer-rigeos-win-release/releases/tag/v2.4.3) |
| Package | `pfminer-rigeos-win-2.4.3.zip`, SHA-256 `0e2188e1f84d3365866522d30498da71a9b14b10c938458acd77de7a682bbd07` |
| Install URL | `https://github.com/getrigeos/pfminer-rigeos-win-release/releases/download/v2.4.3/pfminer-rigeos-win-2.4.3.zip` |

## How it is wrapped

- Only `miner.exe` is taken from the official ZIP, byte-for-byte, and placed at the package root. The official launcher BAT and the macOS metadata in that ZIP are not carried.
- The scripts live in the `pfminer/` folder of the wrapper repository: `R-config.wsf`, `R-run.wsf`, `R-stats.wsf`, plus the shared `R-io.js` and `vendor/json3.js`, the same files as in this SDK's templates.
- R-config passes every pool as a repeated `--proxy` (pfminer's own ordered failover, so `failover` is `native`), the rendered login as `--address`, and `--worker`, `--algorithm` and `--gpu-devices` when set.
- R-run returns those arguments unchanged: pfminer has no local statistics API.
- R-stats therefore reads the console lines the client passes in `output`: the total and per-GPU rate from the newest `event=large.progress` line, trusted only when its timestamp is less than 60 seconds old, and per-GPU accepted, rejected and stale shares from the device table.
- `runtime.json` declares coins `PEARL` (and `PRL` for older sheets), `devices_kind` `gpu`, `pool_format` `stratum` with TLS by default, and `reserved_prefixes` covering every flag the scripts set and every pfminer overclock, fan and temperature flag, which stay with the client.

## Rebuild it with this SDK

```sh
git clone https://github.com/getrigeos/pfminer-rigeos-win-release
gh release download v2.4.3 -R pearlfortune/pearl-miner -p 'miner-windows-v2.4.3.zip'

python3 tools/rigeos_pack.py pack \
  --official miner-windows-v2.4.3.zip --official-exe pearlfortune/miner.exe \
  --official-sha256 66175a802f308e095b64d9975068f4a9e7b1d4941647f7c70183fcb28ff8a1a8 \
  --miner pfminer --version 2.4.3 --coin PEARL --coin PRL \
  --scripts pfminer-rigeos-win-release/pfminer --runtime pfminer-rigeos-win-release/runtime.json \
  --repo getrigeos/pfminer-rigeos-win-release --output dist

python3 tools/rigeos_pack.py verify dist/pfminer-rigeos-win-2.4.3.zip \
  --official miner-windows-v2.4.3.zip --official-exe pearlfortune/miner.exe \
  --public-url https://github.com/getrigeos/pfminer-rigeos-win-release/releases/download/v2.4.3/pfminer-rigeos-win-2.4.3.zip
```

The rebuilt ZIP has the same SHA-256 as the published one (`0e2188e1…bd07`), so anyone can check that the release holds the unmodified official miner and nothing but the published scripts.

## Flight sheet

[PRL.pfminer.pearlfortune.win.2.4.3.json](PRL.pfminer.pearlfortune.win.2.4.3.json) mines PEARL on the official Pearl Fortune TLS endpoints, primary first. It has no wallet: pick one when you import it. The install URL is the wrapper release asset itself, with no mirror. pfminer takes the worker through `--worker`, so the template is `%WAL%`. A fix of the scripts for this same official version would be published as `v2.4.3-r1` with `pfminer-rigeos-win-2.4.3-r1.zip`, and the sheet's `install_url` and `software_version` (`2.4.3-r1`) would change with it.

---

## 中文说明

pfminer 是 Pearl Fortune 官方矿工。它的封装仓库 [getrigeos/pfminer-rigeos-win-release](https://github.com/getrigeos/pfminer-rigeos-win-release) 完全按本 SDK 制作，是可以直接照抄的参考。

| 项目 | 值 |
| --- | --- |
| 官方来源 | [pearlfortune/pearl-miner](https://github.com/pearlfortune/pearl-miner/releases) |
| 官方资产 | `miner-windows-v2.4.3.zip`，SHA-256 `66175a802f308e095b64d9975068f4a9e7b1d4941647f7c70183fcb28ff8a1a8` |
| 其中的矿工 | `pearlfortune/miner.exe`，SHA-256 `cb28b6da97fc762aa62c54ea876217e136dcd2f3278157a6ebf02f4dc7ecf086` |
| 封装 release | [v2.4.3](https://github.com/getrigeos/pfminer-rigeos-win-release/releases/tag/v2.4.3) |
| 封装包 | `pfminer-rigeos-win-2.4.3.zip`，SHA-256 `0e2188e1f84d3365866522d30498da71a9b14b10c938458acd77de7a682bbd07` |
| 安装地址 | `https://github.com/getrigeos/pfminer-rigeos-win-release/releases/download/v2.4.3/pfminer-rigeos-win-2.4.3.zip` |

### 封装方式

- 只从官方 zip 中逐字节取出 `miner.exe`，放在包根目录。官方 zip 里的启动 BAT 和 macOS 元数据不带入。
- 脚本位于封装仓库的 `pfminer/` 目录：`R-config.wsf`、`R-run.wsf`、`R-stats.wsf`，以及共享件 `R-io.js` 和 `vendor/json3.js`（与本 SDK 模板中的文件相同）。
- R-config 把每个矿池作为重复的 `--proxy` 传入（pfminer 自己的有序切换，所以 `failover` 为 `native`），渲染好的登录串作为 `--address`，设置了的话再加 `--worker`、`--algorithm`、`--gpu-devices`。
- R-run 原样返回这些参数：pfminer 没有本地统计 API。
- 因此 R-stats 读取客户端在 `output` 中传来的控制台行：总算力和每卡算力取自最新的 `event=large.progress` 行，且只在其时间戳不超过 60 秒时采用；每卡的有效、拒绝、Stale 份额取自设备表格。
- `runtime.json` 声明币种 `PEARL`（以及兼容旧飞行表的 `PRL`）、`devices_kind` 为 `gpu`、`pool_format` 为 `stratum` 且默认 TLS，`reserved_prefixes` 覆盖脚本设置的全部参数以及 pfminer 的全部超频、风扇、温度参数，这些归客户端管理。

### 用本 SDK 重新打包

```sh
git clone https://github.com/getrigeos/pfminer-rigeos-win-release
gh release download v2.4.3 -R pearlfortune/pearl-miner -p 'miner-windows-v2.4.3.zip'

python3 tools/rigeos_pack.py pack \
  --official miner-windows-v2.4.3.zip --official-exe pearlfortune/miner.exe \
  --official-sha256 66175a802f308e095b64d9975068f4a9e7b1d4941647f7c70183fcb28ff8a1a8 \
  --miner pfminer --version 2.4.3 --coin PEARL --coin PRL \
  --scripts pfminer-rigeos-win-release/pfminer --runtime pfminer-rigeos-win-release/runtime.json \
  --repo getrigeos/pfminer-rigeos-win-release --output dist

python3 tools/rigeos_pack.py verify dist/pfminer-rigeos-win-2.4.3.zip \
  --official miner-windows-v2.4.3.zip --official-exe pearlfortune/miner.exe \
  --public-url https://github.com/getrigeos/pfminer-rigeos-win-release/releases/download/v2.4.3/pfminer-rigeos-win-2.4.3.zip
```

重新打出的 zip 与已发布的 SHA-256 相同（`0e2188e1…bd07`），任何人都可以据此确认 release 里是未修改的官方矿工加上公开的脚本，别无其他。

### 飞行表

[PRL.pfminer.pearlfortune.win.2.4.3.json](PRL.pfminer.pearlfortune.win.2.4.3.json) 在 Pearl Fortune 官方 TLS 端点上挖 PEARL，主矿池在前。它不含钱包，导入时选择钱包。安装地址就是封装 release 的资产本身，不加镜像。pfminer 通过 `--worker` 接收 Worker 名，所以模板是 `%WAL%`。如果同一官方版本的脚本需要修复，会发布为 `v2.4.3-r1` 和 `pfminer-rigeos-win-2.4.3-r1.zip`，飞行表的 `install_url` 和 `software_version`（`2.4.3-r1`）随之修改。
