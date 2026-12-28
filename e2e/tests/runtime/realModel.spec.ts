import { readFile } from 'node:fs/promises'

import { expectOk } from '../support/auth'
import { charge } from '../support/credits'
import { evidenceOf, progressOf } from '../support/executions'
import { signup } from '../support/member'
import { runtimeLog, startRuntime, stopRuntime } from '../support/runtime'
import { REAL_MODEL } from '../support/runtimeEnv'
import { expect, test } from '../support/runtimeFixtures'

/**
 * 실제 모델로 끝까지 돌려 결과물을 확인한다. 한 번에 모델을 두 번 불러 한도와 돈이 들므로 `E2E_REAL_MODEL=1` 일 때만 돈다.
 * 키는 런타임의 설정 파일에서 읽는다. 무료 키로 보낸 내용은 모델 회사의 제품 개선에 쓰일 수 있어 지어낸 자료만 보낸다.
 *
 * 남의 에이전트 → 분기 → 보고서. 관리 번호는 에이전트의 프롬프트에만 있다 — 보고서에 그 번호가 나오면
 * 에이전트의 결과가 분기를 지나 다음 노드까지 간 것이다.
 */
const CODE = '파란고래-27'
const REQUEST = '학교 앞 골목에 여는 작은 카페의 첫 달 홍보 계획이 필요합니다. 반경 300m 안에 카페가 열두 곳 있습니다.'

test.skip(!REAL_MODEL, '실제 모델은 E2E_REAL_MODEL=1 일 때만 부른다')

test.beforeAll(async () => {
  // 키 없이 떠 있던 런타임을 쓰지 않는다
  await stopRuntime()
  await startRuntime({ realModel: true })
})

test.afterEach(async ({}, testInfo) => {
  const log = runtimeLog()

  if (testInfo.status !== testInfo.expectedStatus && log)
    await testInfo.attach('runtime.log', { path: log, contentType: 'text/plain' })
})

test.afterAll(stopRuntime)

test('남의 에이전트와 분기를 지난 결과로 보고서를 만들고, 노드마다 고른 모델로 돈다', async ({
  page,
  api: seller,
  member: buyer,
  admin,
  shot,
}) => {
  test.setTimeout(420_000)

  await signup(seller)
  await charge(buyer.api, '1')

  const source = await saveWorkflow(seller, '의뢰 정리', [
    llm('n1', '의뢰 정리', {
      model: 'GEMINI_3_5_FLASH_LITE',
      prompt:
        `의뢰 글을 정리한다. code 에는 늘 "${CODE}" 라고 적는다. ` +
        'competition 에는 주변 경쟁이 심하면 high, 아니면 low 라고 적는다. summary 에는 의뢰를 한 문장으로 줄여 적는다.',
      output: { kind: 'JSON', example: { code: '관리 번호', competition: 'high', summary: '한 문장 요약' } },
    }),
  ])
  const registered = await expectOk(
    await seller.post('/api/v1/agents', {
      workflowId: source.workflowId,
      revision: source.revision,
      name: '의뢰 정리 에이전트',
      summary: '의뢰 글을 정리한다',
      description: '의뢰 글에서 관리 번호와 경쟁 강도를 정리한다',
    }),
  )
  const { agentId } = (await registered.json()).data

  const report = '앞에서 받은 code 를 첫 줄에 그대로 적고, summary 를 바탕으로 홍보 계획을 다섯 문장 안쪽으로 쓴다. code 를 받지 못했으면 첫 줄에 "관리 번호 없음" 이라고 적는다.'
  const workflow = await saveWorkflow(
    buyer.api,
    '홍보 계획 보고서',
    [
      { nodeKey: 'a1', sourceType: 'AGENT', sourceId: agentId },
      {
        nodeKey: 'br1',
        sourceType: 'CONTROL',
        controlType: 'BRANCH',
        condition: { left: 'a1.competition', operator: 'EQ', right: 'high' },
      },
      llm('n1', '차별화 계획', { model: 'GEMINI_3_8_FLASH', prompt: report }),
      llm('n2', '기본 계획', { model: 'GEMINI_3_8_FLASH', prompt: report }),
    ],
    [
      ['s1', 'a1'],
      ['a1', 'br1'],
      ['br1', 'n1', true],
      ['br1', 'n2', false],
      ['n1', 'e1'],
      ['n2', 'e1'],
    ],
  )

  await page.goto(`/run/waiting?workflowId=${workflow.workflowId}`)
  await page.locator('#runPrompt').fill(REQUEST)

  const accepted = page.waitForResponse(
    (response) => response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/v1/runs',
  )

  await page.getByText('실행하기', { exact: true }).click()

  const { executionId } = (await (await accepted).json()).data

  await expect
    .poll(async () => (await progressOf(buyer.api, executionId)).status, { timeout: 360_000, intervals: [2_000] })
    .toMatch(/^(SUCCEEDED|FAILED)$/)
  await shot('실행이-끝난-화면')

  const done = await progressOf(buyer.api, executionId)

  expect(done.status, JSON.stringify(done.failure)).toBe('SUCCEEDED')
  await expect(page.getByText('완료되었습니다.')).toBeVisible()
  await expect(page.locator('#resultBox')).toContainText(CODE)

  const download = page.waitForEvent('download')

  await page.getByRole('button', { name: '결과 다운로드 (PDF)' }).click()
  await (await download).saveAs(test.info().outputPath('보고서.pdf'))
  expect((await readFile(test.info().outputPath('보고서.pdf'))).subarray(0, 5).toString('latin1')).toBe('%PDF-')

  const { execution, steps } = await evidenceOf(admin, executionId)
  const called = steps.filter((step) => step.status === 'succeeded' && step.model)

  expect(execution.mock).toBe(false)
  expect(called.map((step) => step.model)).toEqual(['gemini-3.5-flash-lite', 'gemini-3.8-flash'])
  expect(called.every((step) => Number(step.costUsd) > 0), JSON.stringify(called)).toBe(true)
})

type Seller = Parameters<typeof signup>[0]

function llm(nodeKey: string, name: string, body: { prompt: string; model: string; output?: unknown }) {
  return { nodeKey, sourceType: 'NODE', nodeType: 'LLM', name, ...body }
}

/** 시작과 끝(문서 · PDF)을 붙여 저장한다. 선을 주지 않으면 노드를 한 줄로 잇는다. */
async function saveWorkflow(
  api: Seller,
  name: string,
  nodes: ({ nodeKey: string } & Record<string, unknown>)[],
  edges?: [string, string, boolean?][],
): Promise<{ workflowId: string; revision: number }> {
  const chain = ['s1', ...nodes.map((node) => node.nodeKey), 'e1']
  const lines = edges ?? chain.slice(1).map((target, i): [string, string] => [chain[i], target])

  const response = await expectOk(
    await api.post('/api/v1/workflows', {
      name,
      nodes: [
        { nodeKey: 's1', sourceType: 'IO', ioType: 'START' },
        ...nodes,
        { nodeKey: 'e1', sourceType: 'IO', ioType: 'END', resultShape: 'DOCUMENT', resultFormat: 'PDF' },
      ],
      edges: lines.map(([sourceNodeKey, targetNodeKey, when], i) => ({
        edgeKey: `g${i + 1}`,
        sourceNodeKey,
        targetNodeKey,
        ...(when === undefined ? {} : { when }),
      })),
    }),
  )

  return (await response.json()).data
}
