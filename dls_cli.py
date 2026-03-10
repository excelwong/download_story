#!/usr/bin/env python3
"""
网页抓取命令行工具 - 使用 Scrapling 绕过 Cloudflare
支持自动翻页、内容过滤
"""

import argparse
import configparser
import os
import sys
from datetime import datetime
from urllib.parse import urlparse

try:
    from scrapling import Fetcher
    import html2text
    from playwright.sync_api import sync_playwright
except ImportError:
    print("请先安装依赖: pip install scrapling html2text msgspec playwright")
    print("然后运行: playwright install chromium")
    sys.exit(1)

# 配置文件路径（与脚本同目录）
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dls_config.ini")

# 常见确认按钮选择器
CONFIRM_SELECTORS = [
    'a:has-text("請按此")', 'a:has-text("满 18 岁, 请按此")', 'a:has-text("滿 18 歲, 請按此")',
    'a:has-text("Confirm")', 'a:has-text("Click Here")', 'a:has-text("Continue")',
    'button:has-text("OK")', 'button:has-text("Accept")', 'button:has-text("Confirm")',
]

# 常见下一页选择器
NEXT_PAGE_SELECTORS = [
    'a:has-text("下一章")', 'a:has-text("下一章节")', 'a:has-text("下一页")', 'a:has-text("下一頁")',
    'a:has-text("Next")', 'a:has-text("»")', 'button:has-text("下一章")', 'button:has-text("Next")',
    'a.next', 'a.next-page', 'a[rel="next"]', 'li.next a', '.pagination a:last-child',
]

# 广告关键词
AD_KEYWORDS = [
    '广告', 'ad', 'ads', 'advertisement', 'sponsored', '推广', '促销',
    'download', '下载', 'subscribe', '订阅', '版权所有', '注册', '登录',
]

# 需要移除的标签
REMOVE_SELECTORS = [
    'nav', 'header', 'footer', 'aside', '.ad', '.ads', '.sidebar',
    '.navigation', '.menu', '.comment', '.social-share',
]


def load_config():
    """加载配置文件"""
    config = configparser.ConfigParser()
    
    # 默认值
    defaults = {
        'timeout': '60',
        'retries': '3',
        'wait_strategy': '1',  # 1=网络空闲, 2=页面加载, 3=DOM加载, 4=等待元素
        'wait_selector': '',   # 如: .content, #main
        'wait_time': '2',
        'auto_confirm': 'true',
        'scroll_load': 'false',
        'auto_next': 'true',
        'filter_ads': 'true',
        'remove_links': 'true',
        'keep_images': 'false',
    }
    
    if os.path.exists(CONFIG_FILE):
        config.read(CONFIG_FILE, encoding='utf-8')
        if 'settings' in config:
            for key in defaults:
                if key in config['settings']:
                    defaults[key] = config['settings'][key]
    
    return defaults


def filter_html_content(html_content, filter_ads=True, remove_links=True, keep_images=False):
    """过滤HTML内容"""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_content, 'html.parser')
        
        if filter_ads:
            for selector in REMOVE_SELECTORS:
                for element in soup.select(selector):
                    element.decompose()
        
        if remove_links:
            for a in soup.find_all('a'):
                if a:
                    a.replace_with(a.get_text())
        
        if not keep_images:
            for img in soup.find_all('img'):
                img.decompose()
        
        return str(soup)
    except Exception as e:
        print(f"[警告] 内容过滤失败: {e}")
        return html_content


def get_wait_strategy(strategy_num):
    """转换等待策略数字为字符串"""
    strategies = {
        '1': 'networkidle',
        '2': 'load',
        '3': 'domcontentloaded',
        '4': 'selector',
    }
    return strategies.get(strategy_num, 'networkidle')


def fetch_with_playwright(url, config, max_pages):
    """使用 Playwright 抓取页面"""
    timeout = int(config['timeout']) * 1000
    wait_strategy = get_wait_strategy(config['wait_strategy'])
    wait_time = int(config['wait_time'])
    auto_confirm = config['auto_confirm'].lower() == 'true'
    scroll_load = config['scroll_load'].lower() == 'true'
    auto_next = config['auto_next'].lower() == 'true'
    wait_selector = config['wait_selector'].strip()
    
    all_html = []
    current_url = url
    pages_count = 0
    real_max = max_pages if max_pages > 0 else 9999
    
    print(f"[信息] 开始抓取: {url}")
    print(f"[信息] 最大页数: {max_pages if max_pages > 0 else '无限制'}")
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        page = context.new_page()
        
        try:
            while current_url and pages_count < real_max:
                pages_count += 1
                print(f"[进度] 正在抓取第 {pages_count} 页...")
                
                # 访问页面
                if wait_strategy == 'selector' and wait_selector:
                    page.goto(current_url, timeout=timeout, wait_until='domcontentloaded')
                    page.wait_for_selector(wait_selector, timeout=timeout)
                else:
                    page.goto(current_url, timeout=timeout, wait_until=wait_strategy)
                
                # 自动确认
                if auto_confirm:
                    for selector in CONFIRM_SELECTORS:
                        try:
                            btn = page.locator(selector).first
                            if btn.is_visible(timeout=500):
                                btn.click()
                                page.wait_for_load_state('networkidle', timeout=5000)
                                break
                        except:
                            continue
                
                # 滚动加载
                if scroll_load:
                    for _ in range(3):
                        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                        page.wait_for_timeout(1000)
                    page.evaluate("window.scrollTo(0, 0)")
                
                # 额外等待
                if wait_time > 0:
                    page.wait_for_timeout(wait_time * 1000)
                
                # 获取内容
                all_html.append(page.content())
                
                # 查找下一页
                next_url = None
                if auto_next and pages_count < real_max:
                    for selector in NEXT_PAGE_SELECTORS:
                        try:
                            next_btn = page.locator(selector).first
                            if next_btn.is_visible(timeout=300):
                                href = next_btn.get_attribute('href')
                                if href and href.startswith('javascript:'):
                                    if href not in ['javascript:void(0)', 'javascript:;']:
                                        old_url = page.url
                                        next_btn.click()
                                        page.wait_for_load_state('networkidle', timeout=5000)
                                        if page.url != old_url:
                                            next_url = page.url
                                            break
                                elif href and href not in ['#', 'javascript:void(0)']:
                                    from urllib.parse import urljoin
                                    next_url = urljoin(current_url, href)
                                    if next_url != current_url:
                                        break
                                    next_url = None
                        except:
                            continue
                    
                    # 尝试从 __NUXT__ 提取 next_id
                    if not next_url:
                        try:
                            next_id = page.evaluate('''() => {
                                if (window.__NUXT__ && window.__NUXT__.data) {
                                    for (const key in window.__NUXT__.data) {
                                        const d = window.__NUXT__.data[key];
                                        if (d && typeof d === 'object' && 'next_id' in d) return d.next_id;
                                    }
                                }
                                return null;
                            }''')
                            if next_id:
                                parsed = urlparse(current_url)
                                next_url = f"{parsed.scheme}://{parsed.netloc}/novel/read/{next_id}"
                        except:
                            pass
                    
                    # 尝试点击按钮
                    if not next_url:
                        for selector in ['button:has-text("下一章")', 'button:has-text("下一页")', 'button:has-text("Next")']:
                            try:
                                btn = page.locator(selector).first
                                if btn.is_visible(timeout=300):
                                    old_url = page.url
                                    old_len = len(page.content())
                                    btn.evaluate('el => el.click()')
                                    for _ in range(5):
                                        page.wait_for_timeout(1000)
                                        if page.url != old_url or abs(len(page.content()) - old_len) > old_len * 0.05:
                                            next_url = page.url
                                            break
                                    if next_url:
                                        break
                            except:
                                continue
                
                if not next_url:
                    print(f"[信息] 已到达最后一页")
                    break
                
                current_url = next_url
            
            title = page.title() if pages_count > 0 else ""
            return "\n\n<!-- PAGE BREAK -->\n\n".join(all_html), title, pages_count
            
        finally:
            browser.close()


def generate_filename(url):
    """生成文件名：URL最后一段 + 年月日"""
    parsed = urlparse(url)
    path = parsed.path.rstrip('/')
    last_segment = path.split('/')[-1] if path else 'output'
    
    # 清理文件名中的非法字符
    safe_name = ''.join(c for c in last_segment if c.isalnum() or c in '-_')
    if not safe_name:
        safe_name = 'output'
    
    date_str = datetime.now().strftime('%Y%m%d')
    return f"{safe_name}_{date_str}.md"


def main():
    parser = argparse.ArgumentParser(description='网页抓取命令行工具')
    parser.add_argument('url', help='要抓取的网址')
    parser.add_argument('-p', '--pages', type=int, default=0, help='最大页数（0=无限制，默认0）')
    parser.add_argument('-o', '--output', help='输出文件路径（默认自动生成）')
    
    args = parser.parse_args()
    
    # 加载配置
    config = load_config()
    print(f"[配置] 超时: {config['timeout']}秒, 重试: {config['retries']}次")
    print(f"[配置] 等待策略: {config['wait_strategy']}, 自动翻页: {config['auto_next']}")
    
    # 抓取
    retries = int(config['retries'])
    last_error = None
    
    for attempt in range(retries):
        try:
            if attempt > 0:
                print(f"[重试] 第 {attempt + 1} 次尝试...")
            
            html_content, title, pages_count = fetch_with_playwright(args.url, config, args.pages)
            
            # 检测拦截
            if len(html_content) < 1000 and ("Access disabled" in html_content or "Cloudflare" in html_content):
                raise Exception("检测到反爬拦截")
            
            break
        except Exception as e:
            last_error = e
            if attempt == retries - 1:
                print(f"[错误] 抓取失败: {e}")
                sys.exit(1)
    
    # 过滤内容
    filter_ads = config['filter_ads'].lower() == 'true'
    remove_links = config['remove_links'].lower() == 'true'
    keep_images = config['keep_images'].lower() == 'true'
    
    print(f"[处理] 过滤广告: {filter_ads}, 移除链接: {remove_links}, 保留图片: {keep_images}")
    
    html_content = filter_html_content(html_content, filter_ads, remove_links, keep_images)
    
    # 转换为 Markdown
    h = html2text.HTML2Text()
    h.ignore_links = remove_links
    h.ignore_images = not keep_images
    h.body_width = 0
    content = h.handle(html_content)
    
    # 生成输出内容
    output = f"URL: {args.url}\n"
    output += f"标题: {title}\n"
    output += f"抓取页数: {pages_count}\n"
    output += f"抓取时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
    output += "=" * 50 + "\n\n"
    output += content
    
    # 保存文件
    output_path = args.output or os.path.join(os.getcwd(), generate_filename(args.url))
    
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(output)
    
    print()
    print("=" * 50)
    print(f"[完成] 共抓取 {pages_count} 页")
    print(f"[完成] 文件已保存: {output_path}")
    print("=" * 50)


if __name__ == '__main__':
    main()
