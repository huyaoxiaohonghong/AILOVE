import assert from 'node:assert/strict'
import test from 'node:test'

import { decodeUtf8Base64, renderMarkdown } from '../src/utils/markdown.ts'

test('renderMarkdown escapes XSS payloads and blocks unsafe link schemes', () => {
  const payload = [
    '<script>alert(1)</script>',
    '<img src=x onerror=alert(1)>',
    '[bad](javascript:alert(1))',
    '[bad2](data:text/html,<script>alert(2)</script>)',
    '[breakout](https://example.com"onclick=alert_1)',
  ].join('\n')

  const html = renderMarkdown(payload)
  assert.equal(html.includes('<script>'), false)
  assert.equal(html.includes('<img'), false)
  assert.equal(html.includes('href="javascript:'), false)
  assert.equal(html.includes('href="data:'), false)
  assert.equal(html.includes('"onclick='), false)
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'))
  assert.ok(html.includes('href="https://example.com&quot;onclick=alert_1"'))
})

test('renderMarkdown renders headings, inline formatting, links, blockquotes, lists, tables, and UTF-8 code blocks', () => {
  const md = [
    '# 主标题',
    '## 二级',
    '### 三级',
    '#### 四级',
    '',
    '这是 **加粗**、*斜体*、~~删除线~~、`<span>code</span>` 与 [官网](https://example.com/guide)。',
    '',
    '> 第一行引用',
    '> 第二行引用',
    '',
    '- 列表一',
    '- 列表二',
    '',
    '1. 步骤一',
    '2. 步骤二',
    '',
    '| 情绪 | 建议 |',
    '| --- | --- |',
    '| 委屈 | 先倾听 |',
    '',
    '```python',
    'print("你好 AILOVE")',
    '```',
  ].join('\n')

  const html = renderMarkdown(md)
  assert.ok(html.includes('<h1 class="md-h md-h1">主标题</h1>'))
  assert.ok(html.includes('<h2 class="md-h md-h2">二级</h2>'))
  assert.ok(html.includes('<h3 class="md-h md-h3">三级</h3>'))
  assert.ok(html.includes('<h4 class="md-h md-h4">四级</h4>'))
  assert.ok(html.includes('<strong>加粗</strong>'))
  assert.ok(html.includes('<em>斜体</em>'))
  assert.ok(html.includes('<del>删除线</del>'))
  assert.ok(html.includes('<code class="md-inline-code">&lt;span&gt;code&lt;/span&gt;</code>'))
  assert.ok(html.includes('href="https://example.com/guide" target="_blank" rel="noopener noreferrer"'))
  assert.ok(html.includes('<blockquote class="md-quote">第一行引用<br />第二行引用</blockquote>'))
  assert.ok(html.includes('<ul class="md-list"><li>列表一</li><li>列表二</li></ul>'))
  assert.ok(html.includes('<ol class="md-list"><li>步骤一</li><li>步骤二</li></ol>'))
  assert.ok(html.includes('<table class="md-table">'))

  const b64Match = /data-copy-b64="([^"]+)"/.exec(html)
  assert.ok(b64Match && b64Match[1])
  assert.equal(decodeUtf8Base64(b64Match[1]), 'print("你好 AILOVE")')
})

test('renderMarkdown closes streaming unclosed code fences gracefully', () => {
  const html = renderMarkdown('先看代码：\n```ts\nconst reply = "抱抱"')
  assert.ok(html.includes('<p class="md-p">先看代码：</p>'))
  assert.ok(html.includes('<div class="md-code-block">'))
  assert.ok(html.includes('<span class="md-code-lang">ts</span>'))
  const b64Match = /data-copy-b64="([^"]+)"/.exec(html)
  assert.ok(b64Match && b64Match[1])
  assert.equal(decodeUtf8Base64(b64Match[1]), 'const reply = "抱抱"')
})

test('renderMarkdown parses YAML frontmatter chips and clickable Obsidian wikilinks safely', () => {
  const md = [
    '---',
    'type: concept',
    'tags: [概念, 投资]',
    '---',
    '',
    '# 服从性测试（CT）',
    '',
    '关联阅读：[[投资与沉没成本]] 与 [[02-方法论与边界|方法论边界]]。',
  ].join('\n')

  const html = renderMarkdown(md)
  assert.equal(html.includes('<hr class="md-hr" />'), false)
  assert.ok(html.includes('<div class="md-frontmatter"'))
  assert.ok(html.includes('<span class="md-fm-chip is-type">concept</span>'))
  assert.ok(html.includes('<span class="md-fm-chip is-tag">#概念</span>'))
  assert.ok(html.includes('<span class="md-fm-chip is-tag">#投资</span>'))
  assert.ok(
    html.includes(
      '<button type="button" class="md-wikilink" data-wikilink="投资与沉没成本">投资与沉没成本</button>',
    ),
  )
  assert.ok(
    html.includes(
      '<button type="button" class="md-wikilink" data-wikilink="02-方法论与边界">方法论边界</button>',
    ),
  )

  // 包含单引号的词条名与 #章节锚点不会因 &#39; HTML 实体被误截断
  const aposHtml = renderMarkdown("详见 [[Don't Panic#section-1|别慌指南]]")
  assert.ok(
    aposHtml.includes(
      '<button type="button" class="md-wikilink" data-wikilink="Don&#39;t Panic">别慌指南</button>',
    ),
  )
})
