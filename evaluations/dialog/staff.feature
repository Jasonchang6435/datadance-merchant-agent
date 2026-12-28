Feature: 员工只在已授权门店核对公开登记资料和本地回放
  Background:
    Given 本机开启员工模式

  Scenario: 访问码无效不能获取会话或旧版数据
    Then 未登录和错误访问码都被拒绝

  Scenario Outline: 门店权限覆盖每个对话操作
    Given 北岸员工已登录
    When 店员问“订单”
    Then 请求南山店的 <op> 被拒绝
    Examples:
      | op |
      | list |
      | open |
      | send |
      | delete |

  Scenario: 客户端不能切换后端指定的回放和应用
    Given 北岸员工已登录
    Then 无法替换回放或指定其他应用

  Scenario: 同号订单分开回放
    Given 主管已登录
    Then 北岸未核销而南山已核销且历史分开

  Scenario: 登记信息与顾客付款独立
    Given 北岸员工已登录
    When 店员问“你好，你能查什么？”
    Then 使用 clarify 并给出“北岸店”
    When 店员问“帮我看看这家店的商户资料”
    And 店员问“查看依据”
    Then 两次都重新查询北岸绑定并且不展示多余字段
    When 店员问“今天的营业额和真实订单查得到吗？”
    Then 使用 clarify 并给出“未接入”

  Scenario: 没有绑定不借用另一门店的资料
    Given 主管已登录
    Then 南山商户资料不调用远端

  Scenario Outline: 资料故障或绑定错误不能回退到模拟数据
    Given 北岸员工已登录
    When 商户服务返回 <failure>
    And 店员问“现在是哪家商户？”
    Then 只报告资料问题 <reason>
    Examples:
      | failure | reason |
      | timeout | unavailable |
      | missing | not_found |
      | malformed | invalid |
      | denied | denied |
      | different_app | mismatch |
      | different_site | mismatch |

  Scenario: 话术缩写保留事实并能进一步解释扣款
    Given 北岸员工已登录
    When 店员问“我的订单支付成功了吗？”
    And 店员问“怎么回复顾客？”
    And 店员问“再简短一点”
    Then 回答更短且保留支付和核销的区别
    When 店员问“会不会重复扣款？”
    Then 使用 checkout 并给出“只看到一笔成功付款”

  Scenario Outline: 访问范围变化后旧会话不能继续
    Given 北岸员工已登录
    When 店员问“订单”
    Then <action> 后不能继续读取旧会话
    Examples:
      | action |
      | 退出 |
      | 切换员工 |
      | 撤销授权 |
      | 登录过期 |
