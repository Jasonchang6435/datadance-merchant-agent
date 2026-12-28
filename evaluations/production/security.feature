Feature: 身份网关后的生产工作台只能在授权范围内使用回放

  Scenario Outline: 身份校验失败时不发会话
    When 网关提供 <problem>
    Then 登录返回 <status> 且不发会话
    Examples:
      | problem | status |
      | 无凭据 | 401 |
      | 其他签发方 | 401 |
      | 其他客户端 | 401 |
      | 已过期 | 401 |
      | 未知公钥 | 401 |
      | 签名不匹配 | 401 |
      | 未获授权 | 403 |
      | 旧访问码 | 403 |
      | 跨站来源 | 403 |

  Scenario: 在有身份的情况下也只允许授权门店
    Given 店员通过企业身份登录
    Then 不接受自报门店或复用旧工具

  Scenario Outline: 每一轮重验授权
    Given 店员通过企业身份登录
    And 店员查询回放
    When <action>
    Then 不再提供原对话
    Examples:
      | action |
      | 管理员撤销身份 |
      | 网关切换账号 |
      | 会话过期 |
      | 员工退出 |

  Scenario: 密文和来源绑定
    Given 店员通过企业身份登录
    And 店员查询回放
    Then 数据库无明文且密文交换后拒绝读取

  Scenario: 轮换保留历史
    Given 店员通过企业身份登录
    And 店员查询回放
    Then 切换新密钥可恢复历史但缺旧密钥会拒绝

  Scenario: 限流与审计
    Given 店员通过企业身份登录
    Then 超额登录被限制且监控不含身份和对话

  Scenario: 就绪失败不降级
    Given 店员通过企业身份登录
    Then 加密配置损坏时拒绝继续且存活检查仍可用

  Scenario: 对话拒绝回显凭据
    Given 店员通过企业身份登录
    Then 敏感输入与无效请求不能回显到响应

  Scenario: 同一编号误配新密钥时拒绝写入
    Given 店员通过企业身份登录
    And 店员查询回放
    Then 错误密钥禁止新对话且回退后只有原对话
