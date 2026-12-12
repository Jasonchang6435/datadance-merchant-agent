Feature: 支付或核销中断后，商户只核对原订单

  Scenario Outline: 根据回执恢复订单进度
    When 商户核对订单快照 <scene>
    Then 订单状态为 <status> 且依据为 <reason>
    And 不允许重新提交交易

    Examples:
      | scene           | status              | reason                 |
      | payment_timeout | payment_pending     | payment_unverified     |
      | payment_failed  | payment_failed      | payment_reverted       |
      | paid            | paid_pending_redeem | redemption_missing     |
      | redeem_timeout  | redeem_pending      | redemption_unverified  |
      | redeem_failed   | paid_pending_redeem | redemption_reverted    |
      | completed       | completed           | redemption_verified    |
      | duplicate       | completed           | duplicate_reverted     |
      | replayed        | completed           | redemption_verified    |
      | conflict        | review_required     | inconsistent_evidence  |

  Scenario: 多名客服并发查同一订单
    When 12 个请求同时核对已付款的订单
    Then 所有请求只返回同一笔成功支付且不重发
    And 取回核销回执后首次查单和重复乱序查单的结果完全相同
