# 判定说明（从 samples.csv 表头下方移出）

FP：错的、或凭空多出来的（如路径拼接错、字段类型错）。
PARTIAL：方向对但要素缺失（如路径对、缺 path 变量）。PARTIAL 不计入 TP，单独统计。
UNKNOWN：证据不足以判断（会单列，不进分母）。
