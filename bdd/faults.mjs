// Local-only fault injection. The Agent has no access to this driver or its signers.
import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { Contract, keccak256 } from 'ethers'
import { getKeyHash } from './dist/esm/index.js'
import { withRobotFixtures } from './tools/token-simulator/robot.mjs'

const out = process.argv[3]
const config = JSON.parse(await readFile('tools/token-simulator/config.robot-campaign.json', 'utf8'))
config.network = { mode: 'local', chainId: 31337 }
config.campaign.tokenSource = 'inventory'

// An exclusive reservation survives loss of the response. Never retry an ambiguous send.
async function once(key, dispatch) {
  const file = join(out, key + '.claim')
  try {
    await writeFile(file, key, { flag: 'wx', mode: 0o600 })
  } catch (e) {
    if (e.code === 'EEXIST') return false
    throw e
  }
  await dispatch()
  return true
}

await withRobotFixtures(config, async ({ localHarness, rpcUrl, assetAddresses, localRoles, funder }) => {
  assert.equal(localHarness, true)
  assert.match(rpcUrl, /^http:\/\/127\.0\.0\.1:\d+$/)
  const { merchant, treasury } = localRoles
  const provider = funder.provider
  assert.equal(await provider.send('eth_chainId', []), '0x7a69')
  const nft = new Contract(assetAddresses.nft, JSON.parse(await readFile('src/abi/DDCNFT.json')).abi, merchant)
  const token = new Contract(assetAddresses.erc20, [
    'function transfer(address,uint256) returns(bool)', 'function balanceOf(address) view returns(uint256)'
  ], funder)
  const due = 10n ** 18n
  const secret = randomBytes(32).toString('hex')
  const holder = getKeyHash(secret)
  const id = BigInt('0x01' + randomBytes(23).toString('hex'))
  const order = { id: 'local-checkout-1', chain: 31337, buyer: funder.address.toLowerCase(),
    merchant: merchant.address.toLowerCase(), currency: token.target.toLowerCase(),
    coupon: nft.target.toLowerCase(), token: String(id), holder, amount: String(due) }
  const attempts = {}
  async function observe(name, step, hash) {
    const r = await provider.waitForTransaction(hash, 1, 10000)
    assert.ok(r && r.hash === hash)
    assert.equal((await provider.getBlock(r.blockNumber)).hash, r.blockHash)
    attempts[name] = { orderId: order.id, step, hash, receipt: {
      chain: 31337, hash: r.hash, sender: r.from.toLowerCase(), target: r.to.toLowerCase(),
      block: r.blockNumber, blockHash: r.blockHash, status: r.status,
      logs: r.logs.map(l => ({ address: l.address.toLowerCase(), topics: l.topics, data: l.data }))
    } }
    return r.status
  }
  async function race(step, wallet, request) {
    const key = order.id + '-' + step
    const journal = join(out, key + '.json')
    const sent = await Promise.all(Array.from({ length: 12 }, () => once(key, async () => {
      const raw = await wallet.signTransaction(await wallet.populateTransaction(request))
      const hash = keccak256(raw)
      await writeFile(journal, JSON.stringify({ step, hash }), { flag: 'wx', mode: 0o600 })
      await provider.broadcastTransaction(raw)
      // Simulate interruption before storing the receipt. Discard the send result.
    })))
    assert.equal(sent.filter(Boolean).length, 1)
    assert.equal(await once(key, () => assert.fail('unexpected resend')), false)
    const saved = JSON.parse(await readFile(journal))
    assert.equal(await observe(step, saved.step, saved.hash), 1)
  }
  await (await nft.mint(id, holder)).wait()
  const gas = { gasLimit: 300000n }
  // Empty payer first. Fund enough for TWO payments so a duplicate would be visible.
  const failed = await token.transfer(merchant.address, due, gas)
  assert.equal(await observe('payFailed', 'pay', failed.hash), 0)
  await (await token.connect(treasury).transfer(funder.address, due * 2n)).wait()
  const before = await token.balanceOf(merchant.address)
  await race('pay', funder, await token.transfer.populateTransaction(merchant.address, due))
  const bad = await nft.destroy(id, 'invalid-local-secret', gas)
  assert.equal(await observe('redeemFailed', 'redeem', bad.hash), 0)
  await race('redeem', merchant, await nft.destroy.populateTransaction(id, secret))
  // Deliberately bypass the test driver's reservation once to measure contract behavior.
  const duplicate = await nft.destroy(id, secret, gas)
  const duplicateStatus = await observe('duplicate', 'redeem', duplicate.hash)
  const delta = (await token.balanceOf(merchant.address)) - before
  assert.equal(delta, due)
  assert.equal(await token.balanceOf(funder.address), due)
  console.log({ requestsPerRace: 12, paid: String(delta), duplicateStatus })
  await writeFile(join(out, 'checkout.json'), JSON.stringify({ order, attempts }, null, 2) + '\n', { flag: 'wx' })
})
