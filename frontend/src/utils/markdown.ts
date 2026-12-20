import { marked } from 'marked'
import DOMPurify from 'dompurify'

export function renderAnswer(text: string, sourceCount: number): string {
  const root = document.createElement('div')
  root.innerHTML = DOMPurify.sanitize(marked.parse(text, { async: false, gfm: true, breaks: true }), {
    ALLOWED_TAGS: ['p','br','strong','em','del','blockquote','pre','code','ul','ol','li','table','thead','tbody','tr','th','td','h1','h2','h3','h4','h5','h6','hr','a'],
    ALLOWED_ATTR: ['href','title'], ALLOW_DATA_ATTR: false, ALLOW_ARIA_ATTR: false,
  })
  root.querySelectorAll('a').forEach(link => { link.target = '_blank'; link.rel = 'noopener noreferrer' })
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  const nodes: Text[] = []
  while (walker.nextNode()) nodes.push(walker.currentNode as Text)
  for (const node of nodes) {
    if (node.parentElement?.closest('a,code,pre,button')) continue
    const text = node.textContent || ''
    const matches = [...text.matchAll(/\[(\d+)\]/g)].filter(m => Number(m[1]) >= 1 && Number(m[1]) <= sourceCount)
    if (!matches.length) continue
    const fragment = document.createDocumentFragment()
    let offset = 0
    for (const match of matches) {
      const start = match.index!
      fragment.append(text.slice(offset, start))
      const button = document.createElement('button')
      button.type = 'button'; button.className = 'inline-citation'
      button.dataset.citation = String(Number(match[1]) - 1)
      button.setAttribute('aria-label', `查看引用 ${Number(match[1])}`)
      button.textContent = match[0]; fragment.append(button)
      offset = start + match[0].length
    }
    fragment.append(text.slice(offset)); node.replaceWith(fragment)
  }
  return root.innerHTML
}
