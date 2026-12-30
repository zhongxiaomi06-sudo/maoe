# 接口

本机工具只接收 story 与固定登记 ID。网页复用 POST /api/intake，精确字段为 action=story、id、version，沿用现有鉴权和同源检查。独立适配器不接受文件名，只读既定目录。内部受限数据为 {id,identity,files:[{path,sha256,content}]}。任务书 path 记为 task.md，其余均为工程内逻辑路径。单文件至多 256 KiB，总文件内容至多 2 MiB，调用限时，无重试。

auditStories({id,files}) 的 files 是逻辑名到字符串的映射。公开结果为 {id,version,fingerprint,files:[{path,sha256}],audit}，audit 含 stories、findings、stats。仅输出经过校验的结构化字段。错项目、错版本、异常输入、超限或读取错误停止，不关闭其他项目。
