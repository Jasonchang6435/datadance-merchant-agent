// Copied into a temporary SDK tree by capture.py. No remote mode or wallet inputs.
import assert from 'node:assert/strict'
import { readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { runRobot, withRobotFixtures } from './tools/token-simulator/robot.mjs'

const [, , seed, out] = process.argv
const config = JSON.parse(await readFile('tools/token-simulator/config.robot-campaign.json', 'utf8'))
Object.assign(config, { seed, accounts: 5, transactions: 60, network: { mode: 'local', chainId: 31337 } })
Object.assign(config.campaign, { coupons: 8, tokenSource: 'inventory', redeemProbability: 1 })

await withRobotFixtures(config, async fixture => {
  assert.match(fixture.rpcUrl, /^http:\/\/127\.0\.0\.1:\d+$/)
  assert.equal(fixture.localHarness, true)
  async function rpc(method, ...params) {
    const res = await fetch(fixture.rpcUrl, {
      method: 'POST', redirect: 'error', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
      signal: AbortSignal.timeout(5000)
    })
    const { result, error } = await res.json()
    assert.ok(res.ok && !error && result, method)
    return result
  }
  assert.equal(await rpc('eth_chainId'), '0x7a69')
  const { report } = await runRobot(config, { ...fixture, outputDir: join(out, 'sdk') })
  assert.equal(report.status, 'verified')
  const transactions = []
  for (const step of report.businessSteps) {
    const receipt = await rpc('eth_getTransactionReceipt', step.hash)
    const block = await rpc('eth_getBlockByNumber', receipt.blockNumber, false)
    assert.equal(receipt.transactionHash, step.hash)
    assert.equal(receipt.status, '0x1')
    assert.equal(receipt.blockHash, block.hash)
    assert.equal(block.hash, step.blockHash)
    assert.ok(block.transactions.includes(step.hash))
    assert.equal(receipt.from, step.sender.toLowerCase())
    assert.equal(receipt.to, step.contractAddress.toLowerCase())
    const logs = receipt.logs.map(log => {
      assert.equal(log.transactionHash, step.hash)
      assert.equal(log.blockHash, block.hash)
      assert.equal(log.removed, false)
      return { address: log.address, topics: log.topics, data: log.data }
    })
    const { action, hash, tokenId, orderId, toKeyHash, beneficiary } = step
    transactions.push({ action, hash, tokenId, orderId, toKeyHash, beneficiary, sender: receipt.from,
      target: receipt.to, block: Number(block.number), blockHash: block.hash,
      status: Number(receipt.status), logs })
  }
  const replay = { schema: 1, seed, chain: report.chainId, observed: report.finishedAt,
    targets: report.targets, users: report.addresses, merchant: report.roles.merchant,
    orders: report.campaign.orders, coupons: report.campaign.coupons, transactions }
  await writeFile(join(out, 'replay.json'), JSON.stringify(replay, null, 2) + '\n', { flag: 'wx' })
  console.log(report.counts)
})
