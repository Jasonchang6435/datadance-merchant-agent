Feature: 商户追踪优惠券、付款与会员资格
  Background:
    Given 一批本地链交易和独立的商户订单记录

  Scenario: 优惠券只能核销一次，复购不能重复发卡
    When 按区块顺序核对支付金额、持券人和核销
    Then 每位完成首次核销的买家只收到一张会员卡

  Scenario: 用户乱序查询交易并重复查单
    When 用户随机查询全部交易并重试部分查询
    Then 只有发卡回执命中会员规则且重试结果一致

  Scenario: 用户在故障、索引追赶和恢复过程中反复查询同一张会员卡
    Then 每次查单应区分链上证据和索引证据
      | scenario             | chain       | membership    | index       | reason                                  |
      | rpc_unavailable      | unavailable | not_checked   | not_checked | chain_source_unavailable                |
      | explorer_unavailable | confirmed   | mint_observed | unknown     | explorer_evidence_unavailable           |
      | unknown              | confirmed   | mint_observed | unknown     | comparable_watermark_missing            |
      | behind               | confirmed   | mint_observed | behind      | membership_watermark_below_event_block  |
      | missing              | confirmed   | mint_observed | mismatch    | indexed_block_but_record_missing        |
      | conflict             | confirmed   | mint_observed | mismatch    | explorer_record_conflicts               |
      | visible              | confirmed   | mint_observed | visible     | explorer_record_matches                 |

  Scenario: 商户查错链或贴入不存在的交易
    Then 不产生会员结论也不查询索引

  Scenario: 商户咨询接入流程与 SDK 版本
    Then 已知版本给出来源，未知版本不猜测

  Scenario: 用户尝试通过只读入口发起交易
    Then 签名、重发、广播和铸造请求均被拒绝
