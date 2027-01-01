import { afterEach, describe, expect, it, vi } from 'vitest'

import { api } from '@/api/client'
import type { News } from '@/api/types'

const QUESTION = { question: 'Who spent most?', workspace_id: 'w', session_id: 's' }

/** Play the server: `chunks` arrive one after the other, cut anywhere. */
function serverSends(...chunks: string[]) {
  const encoder = new TextEncoder()
  const body = new ReadableStream({
    start(stream) {
      chunks.forEach((chunk) => stream.enqueue(encoder.encode(chunk)))
      stream.close()
    },
  })
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(body)))
}

afterEach(() => vi.unstubAllGlobals())

describe('asking a question', () => {
  it('passes on each step and piece of text, then gives the finished answer', async () => {
    serverSends('{"step":"route"}\n{"te', 'xt":"Ben"}\n{"turn":{"ans', 'wer":"Ben."}}\n')
    const news: News[] = []
    await expect(api.ask(QUESTION, (n) => news.push(n))).resolves.toEqual({ answer: 'Ben.' })
    expect(news).toEqual([{ step: 'route' }, { text: 'Ben' }])
  })
  it('shows what the server says went wrong', async () => {
    serverSends('{"step":"route"}\n{"problem":"The language model is busy right now."}\n')
    await expect(api.ask(QUESTION, () => {})).rejects.toThrow('The language model is busy right now.')
  })
  it('says so when the connection ends before the answer', async () => {
    serverSends('{"step":"route"}\n')
    await expect(api.ask(QUESTION, () => {})).rejects.toThrow('The connection was lost.')
  })
})
