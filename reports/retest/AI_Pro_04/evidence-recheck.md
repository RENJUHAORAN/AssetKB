# DTO 字段证据行号复核（S4-B）

> 旧行号来自偏移 bug（PF-028），已修复；下表用修正后的解析重算。
> 同时比对了适配器抽出的类型与源码声明类型。

| sample_id | 旧 evidence | 新 evidence | 该行实际内容 | 适配器类型 | 金标准类型 | 结论 |
|---|---|---|---|---|---|---|
| DTO-BookRequest-author | `42` | `30` | `private String author;` | String | String | 行号已修正，且抽取值与代码一致 |
| DTO-BookRequest-category | `48` | `33` | `private String category;` | String | String | 行号已修正，且抽取值与代码一致 |
| DTO-BookRequest-description | `78` | `48` | `private String description;` | String | String | 行号已修正，且抽取值与代码一致 |
| DTO-BookRequest-isbn | `26` | `22` | `private String isbn;` | String | String | 行号已修正，且抽取值与代码一致 |
| DTO-BookRequest-publishYear | `62` | `40` | `private Integer publishYear;` | Integer | Integer | 行号已修正，且抽取值与代码一致 |
| DTO-BookRequest-publisher | `54` | `36` | `private String publisher;` | String | String | 行号已修正，且抽取值与代码一致 |
| DTO-BookRequest-title | `34` | `26` | `private String title;` | String | String | 行号已修正，且抽取值与代码一致 |
| DTO-BookRequest-totalCopies | `72` | `45` | `private Integer totalCopies;` | Integer | Integer | 行号已修正，且抽取值与代码一致 |
| DTO-BorrowRequest-bookId | `19` | `16` | `private Long bookId;` | Long | Long | 行号已修正，且抽取值与代码一致 |
| DTO-BorrowRequest-memberId | `25` | `19` | `private Long memberId;` | Long | Long | 行号已修正，且抽取值与代码一致 |
