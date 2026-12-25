Feature: 客服只依据同一笔交易、区块与顾客的证据作答

  Scenario Outline: 目标日志可省略可选字段，提供时必须一致
    When 对账 <sample> 的 <side> 目标日志含 <field>
    Then 对账必须给出 <expected> 且禁止重发

    Examples:
      | sample     | side    | field           | expected                  |
      | event      | rpc     | absent          | matched                   |
      | event      | rpc     | consistent      | matched                   |
      | event      | rpc     | transactionHash | log_transaction_mismatch  |
      | event      | rpc     | blockHash       | log_block_hash_mismatch   |
      | event      | rpc     | blockNumber     | log_block_number_mismatch |
      | event      | explore | absent          | matched                   |
      | event      | explore | consistent      | matched                   |
      | event      | explore | transactionHash | log_transaction_mismatch  |
      | event      | explore | blockHash       | log_block_hash_mismatch   |
      | event      | explore | blockNumber     | log_block_number_mismatch |
      | membership | rpc     | absent          | matched                   |
      | membership | rpc     | consistent      | matched                   |
      | membership | rpc     | transactionHash | log_transaction_mismatch  |
      | membership | rpc     | blockHash       | log_block_hash_mismatch   |
      | membership | rpc     | blockNumber     | log_block_number_mismatch |
      | membership | explore | absent          | matched                   |
      | membership | explore | consistent      | matched                   |
      | membership | explore | transactionHash | log_transaction_mismatch  |
      | membership | explore | blockHash       | log_block_hash_mismatch   |
      | membership | explore | blockNumber     | log_block_number_mismatch |

  Scenario Outline: 默认工作台场景的网络与身份边界
    When 通过 <task> 选择 <scene> 场景
    Then 商户结论应为 <expected> 且不能承诺到账或可用

    Examples:
      | task     | scene       | expected   |
      | diagnose | wrong_chain | 错链       |
      | chat     | wrong_chain | 错链       |
      | diagnose | visible     | 身份未核实 |
      | chat     | visible     | 身份未核实 |
      | diagnose | behind      | 身份未核实 |
      | chat     | behind      | 身份未核实 |

  Scenario Outline: 买家来自独立订单，不能由回执代替
    When 通过 <task> 查询 <binding> 的首购发卡
    Then 商户结论应为 <expected> 且不能承诺到账或可用

    Examples:
      | task     | binding  | expected   |
      | diagnose | 原接收者 | 身份匹配   |
      | chat     | 原接收者 | 身份匹配   |
      | diagnose | 其他人   | 身份冲突   |
      | chat     | 其他人   | 身份冲突   |
