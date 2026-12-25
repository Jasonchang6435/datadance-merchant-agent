Feature: 工作台按来源核验，默认不发出网络请求

  Scenario: 版本与证据可追溯
    When 商户在源码库查询 mintMembership 参数
    Then 第一条引用是固定版本的 sdk-mint

  Scenario: 不支持的接口不生成答案
    When 商户在源码库查询 xyz123
    Then 当前版本没有引用且结论提示证据不足

  Scenario Outline: 离线工作台拒绝测试网调用
    When 商户在离线工作台选择 <sample>
    Then 请求在调用工具前被拒绝
    Examples:
      | sample     |
      | membership |
      | deployment |
      | event      |

  Scenario: 用户保留默认网络并选择错链演示
    When 使用工作台默认链与交易选择错链
    Then 工作台拒绝给出发卡结论且没有读取回执
