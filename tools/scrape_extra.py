"""抓取另外两个题源，输出到 data/bank/

- 小林「大模型面试题」6 个专栏：Agent/RAG/工具调用/大模型工程/LangChain/AI编程
  （xiaolinnote.com，一题一页） -> xiaolin_ai.json
- 苏青羽《设计模式八股文（C++实现）》（单页，按 h2 拆题） -> design_suqingyu.json

用法: python tools/scrape_extra.py [--cached]
"""
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

from tagging import auto_tags

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "scrape"
DATA = ROOT / "data" / "bank"

AGENT_BASE = "https://xiaolinnote.com"
AGENT_INDEX = AGENT_BASE + "/ai/agent/agent_info.html"
DESIGN_URL = "https://blog.suqingyu.com/archives/77ad209a-562b-4810-991f-53c72245ccda"


def fetch(url: str, path: Path, cached: bool) -> str:
    if cached and path.exists():
        return path.read_text(encoding="utf-8")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    time.sleep(0.5)
    return text


def strip_tags(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def plain_code(m: re.Match) -> str:
    """把 shiki 高亮过的代码块还原成纯文本，交给前端 highlight.js 统一着色"""
    lang = m.group(1) or "plaintext"
    code = re.sub(r"<[^>]+>", "", m.group(2))
    return f'<pre><code class="language-{lang}">{code}</code></pre>'


def polish(s: str) -> str:
    s = re.sub(r'<div class="language-([\w+-]*)[^"]*"[^>]*><pre[^>]*><code[^>]*>(.*?)</code></pre>.*?</div>',
               plain_code, s, flags=re.S)
    # 标题锚点 <a class="header-anchor"><span>xx</span></a> 只留文字；标题降两级，配合页面样式
    s = re.sub(r'<a class="header-anchor"[^>]*>(?:<span>)?(.*?)(?:</span>)?</a>', r"\1", s, flags=re.S)
    s = re.sub(r"<(/?)h3([ >])", r"<\1h4\2", s)
    s = re.sub(r"<(/?)h2([ >])", r"<\1h3\2", s)
    s = re.sub(r' (id|tabindex)="[^"]*"', "", s)
    s = s.replace("<img ", '<img loading="lazy" referrerpolicy="no-referrer" ')
    s = s.replace('<a href="http', '<a target="_blank" rel="noopener" href="http')
    return s.strip()


# 大模型面试题的 6 个专栏：目录名 -> 标签
AI_SECTIONS = {
    "agent": "Agent", "rag": "RAG", "tools": "LLM工具调用",
    "llm": "大模型工程", "langchain": "LangChain", "coding": "AI编程",
}


def scrape_ai(cached: bool) -> list[dict]:
    # 任意一页的侧边栏都列出了全部 6 个专栏的题目，按侧边栏顺序编号
    index = fetch(AGENT_INDEX, CACHE / "ai_index.html", cached)
    links = [l for l in dict.fromkeys(re.findall(r'href="(/ai/(\w+)/[^"#]+)"', index))
             if l[1] in AI_SECTIONS and not l[0].endswith("_info.html")]
    out, counter = [], {}
    for link, sec in links:
        page = fetch(AGENT_BASE + link, CACHE / "ai" / sec / link.rsplit("/", 1)[1], cached)
        body = page[page.find('<div id="markdown-content">'):]
        body = body[:body.find("</div><!---->")]
        head = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
        title = re.sub(r"^\d+\.\s*", "", strip_tags(head.group(1)))
        answer = body[head.end():]
        # 去掉文末公众号推广（「对了，xxx 的面试题会在公众号…」）
        answer = re.split(r"(?:<hr>\s*)?<p>对了，[^<]*面试题会在", answer)[0]
        counter[sec] = counter.get(sec, 0) + 1
        out.append({
            "id": f"xl-{sec}-{counter[sec]:03d}",
            "category": "大模型与Agent",
            "title": title,
            "answer": polish(answer),
            "format": "html",
            "source": "小林coding",
            "tags": [AI_SECTIONS[sec]] + auto_tags(title),
            "url": AGENT_BASE + link,
        })
    return out


def scrape_design(cached: bool) -> list[dict]:
    page = fetch(DESIGN_URL, CACHE / "design.html", cached)
    body = page[page.find('data-target="Post"'):page.find('<div class="admire-content">')]
    parts = re.split(r"(<h[12] id=\"[^\"]*\">.*?</h[12]>)", body, flags=re.S)
    out, section = [], ""
    for i in range(1, len(parts), 2):
        head, content = parts[i], parts[i + 1]
        title = strip_tags(head)
        if head.startswith("<h1"):
            section = title
            continue
        if section == "参考资料":
            continue
        # 题目里出现的具体模式名作为标签，比如「单例模式（饿汉式）的优缺点？」-> 单例模式
        m = re.search(r"(单例|简单工厂|工厂方法|抽象工厂|工厂|适配器|装饰器|代理|外观|模版方法|策略|观察者)", title)
        tags = [section] + ([m.group(1) + "模式"] if m else [])
        if "原则" in title or "法则" in title:
            tags.append("设计原则")
        anchor = re.search(r'id="([^"]*)"', head).group(1)
        out.append({
            "id": f"design-{len(out) + 1:03d}",
            "category": "设计模式",
            "title": title,
            "answer": polish(content),
            "format": "html",
            "source": "苏青羽的小窝",
            "tags": tags + auto_tags(title),
            "url": f"{DESIGN_URL}#{anchor}",
        })
    return out


def main():
    cached = "--cached" in sys.argv
    for name, fn in (("xiaolin_ai", scrape_ai), ("design_suqingyu", scrape_design)):
        qs = fn(cached)
        (DATA / f"{name}.json").write_text(json.dumps(qs, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{name}: {len(qs)} 题")


if __name__ == "__main__":
    main()
