"""富文本白名单清洗。

设计原则：
1. 白名单，不是黑名单 —— 只放行明确列出的标签/属性，其余一律丢弃或拆壳。
2. 危险标签连内容一起删（script/style/iframe/svg...），普通未知标签只拆壳、保留文字。
3. URL 属性（href/src）校验 scheme，拦 javascript:/vbscript:/data:/file:。
4. 不保留任何 on* 事件属性与 style 内联样式。

不引第三方库：项目已依赖 beautifulsoup4，够用且逻辑可解释。
"""
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Comment

# 允许保留的标签（其余标签会被"拆壳"，文字保留）
ALLOWED_TAGS = {
    'p', 'br', 'div', 'span', 'hr',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'strong', 'b', 'em', 'i', 'u', 's', 'del', 'sub', 'sup', 'mark',
    'ul', 'ol', 'li', 'blockquote', 'pre', 'code',
    'a', 'img',
    'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td',
    'figure', 'figcaption',
}

# 连内容一起删除的标签：这些标签内部的东西没有"安全版本"
DROP_WITH_CONTENT = {
    'script', 'style', 'iframe', 'frame', 'frameset', 'object', 'embed',
    'applet', 'form', 'input', 'button', 'select', 'textarea', 'option',
    'link', 'meta', 'base', 'svg', 'math', 'template', 'noscript',
}

# 各标签允许保留的属性；'*' 为所有标签通用
ALLOWED_ATTRS = {
    '*': {'class'},
    'a': {'href', 'title'},
    'img': {'src', 'alt', 'width', 'height'},
    'td': {'colspan', 'rowspan'},
    'th': {'colspan', 'rowspan'},
    'ol': {'start'},
}

URL_ATTRS = {'href', 'src'}

# 只允许 http / https / 相对路径
SAFE_SCHEMES = {'', 'http', 'https'}

_CTRL_RE = re.compile(r'[\x00-\x20]+')

# 清洗后的 HTML 里不该出现的残留，供自检/测试使用
FORBIDDEN_MARKERS = ('<script', 'onerror=', 'onload=', 'onclick=', 'javascript:')


def _is_safe_url(value):
    """只放行 http/https/相对路径，挡掉 javascript:、data:、vbscript: 等。"""
    if not value:
        return False
    if isinstance(value, (list, tuple)):
        value = ' '.join(str(v) for v in value)
    v = str(value).strip()
    # 浏览器会忽略 URL 里的控制字符与空白，"java\tscript:" 仍会被执行，先归一化
    v = _CTRL_RE.sub('', v)
    if not v:
        return False
    try:
        parsed = urlparse(v)
    except ValueError:
        return False
    return parsed.scheme.lower() in SAFE_SCHEMES


def clean_html(raw):
    """把用户提交的富文本清洗成白名单 HTML。"""
    if not raw:
        return ''
    soup = BeautifulSoup(raw, 'html.parser')

    # 1. 危险标签连内容删除
    for tag in soup.find_all(DROP_WITH_CONTENT):
        tag.decompose()

    # 2. 删掉 HTML 注释（注释也能藏条件注释技巧）
    for node in soup.find_all(string=lambda text: isinstance(text, Comment)):
        node.extract()

    # 3. 逐个标签过白名单
    for tag in soup.find_all(True):
        if tag.name not in ALLOWED_TAGS:
            tag.unwrap()          # 拆壳：去掉标签本身，保留里面的文字
            continue

        allowed = ALLOWED_ATTRS.get(tag.name, set()) | ALLOWED_ATTRS['*']
        kept = {}
        for key, value in tag.attrs.items():
            name = key.lower()
            if name.startswith('on') or name == 'style':
                continue                      # 事件属性与内联样式一律丢
            if name not in allowed:
                continue
            if name in URL_ATTRS and not _is_safe_url(value):
                continue
            kept[name] = value
        tag.attrs = kept

        # 外链统一加 rel，避免 target=_blank 的反向钓鱼与权重传递
        if tag.name == 'a' and tag.get('href'):
            tag.attrs['href'] = _CTRL_RE.sub('', str(tag['href']).strip())
            tag['rel'] = 'noopener noreferrer nofollow'

    return str(soup)


def html_to_text(raw, limit=255):
    """从（已清洗的）HTML 里抽纯文本，用于摘要。"""
    if not raw:
        return ''
    text = BeautifulSoup(raw, 'html.parser').get_text(separator=' ', strip=True)
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:limit]


def looks_clean(html):
    """粗检：清洗结果里是否还有明显的危险痕迹（测试用）。"""
    lowered = (html or '').lower()
    return not any(marker in lowered for marker in FORBIDDEN_MARKERS)
