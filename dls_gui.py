#!/usr/bin/env python3
"""
网页抓取工具 - 使用 Scrapling 绕过 Cloudflare
支持多种抓取模式：快速、动态、隐身
自动跳过导入页/确认页
支持动态加载内容等待
支持自动翻页
"""

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext
import threading
import os
from datetime import datetime

try:
    from scrapling import Fetcher, DynamicFetcher
    import html2text
    from playwright.sync_api import sync_playwright
    
    # 尝试导入 StealthyFetcher（需要 patchright）
    try:
        from scrapling import StealthyFetcher
        STEALTHY_AVAILABLE = True
    except ImportError:
        STEALTHY_AVAILABLE = False
        
except ImportError:
    print("请先安装依赖: pip install scrapling html2text msgspec playwright")
    print("然后运行: playwright install chromium")
    print("如需超强模式: pip install patchright")
    exit(1)


# 常见确认按钮选择器
CONFIRM_SELECTORS = [
    'a:has-text("請按此")',
    'a:has-text("满 18 岁, 请按此")',
    'a:has-text("滿 18 歲, 請按此")',
    'a:has-text("Confirm")',
    'a:has-text("Click Here")',
    'a:has-text("Continue")',
    'a:has-text("Enter")',
    'button:has-text("OK")',
    'button:has-text("Accept")',
    'button:has-text("Confirm")',
    'button:has-text("Continue")',
    'input[type="button"][value*="Confirm"]',
    'input[type="button"][value*="Continue"]',
    'input[type="submit"][value*="Confirm"]',
]

# 常见下一页/下一章按钮选择器
NEXT_PAGE_SELECTORS = [
    # 下一章（小说网站常用）
    'a:has-text("下一章")',
    'a:has-text("下一章节")',
    'a:has-text("下一章»")',
    'a:has-text("下章")',
    'a:has-text("章节:下一章")',
    'button:has-text("下一章")',
    'input[type="button"][value*="下一章"]',
    # 下一页
    'a:has-text("下一页")',
    'a:has-text("下一頁")',
    'a:has-text(">")',
    'a:has-text("»")',
    'a:has-text("Next")',
    'a:has-text("Next Page")',
    'button:has-text("Next")',
    # 通用选择器
    'a.next',
    'a.next-page',
    'a.next-chapter',
    'a[rel="next"]',
    'li.next a',
    '.pagination a:last-child',
    '.pager-next a',
    '.chapter-nav a:last-child',
    '.chapter-next',
    'a:has(img[alt="Next"])',
    'a:has(img[alt="下一章"])',
    'a:has(img[alt="下一页"])',
]

# 广告和无关内容关键词
AD_KEYWORDS = [
    '广告', 'ad', 'ads', 'adv', 'advertisement', 'sponsored',
    '推广', '促销', '优惠', '折扣', '限时',
    'download', '下载', 'subscribe', '订阅',
    'follow us', '关注我们', 'share', '分享',
    'copyright', '版权所有', 'all rights reserved',
    'sitemap', '网站地图', 'rss', 'feed','商务合作','客服联系','联系我们','投放广告',
    '注册', '登录', 'sign up', 'sign in', 'login', 'register',
]

# 需要移除的HTML标签（广告、导航等）
REMOVE_SELECTORS = [
    'nav', 'header', 'footer', 'aside',
    '.ad', '.ads', '.advertisement', '.sponsored',
    '.sidebar', '.navigation', '.menu', '.nav',
    '.footer', '.header', '.comment', '.comments',
    '.related', '.recommend', '.promotion',
    '.social-share', '.share-buttons',
    '#ad', '#ads', '#advertisement',
    '[class*="ad-"]', '[class*="ads-"]', '[id*="ad-"]',
]


def filter_html_content(html_content, filter_ads=True, filter_links=False, keep_images=True):
    """
    过滤HTML内容，移除广告、导航等无关内容
    
    Args:
        html_content: 原始HTML内容
        filter_ads: 是否过滤广告
        filter_links: 是否移除超链接（彻底移除包含链接的整个元素）
        keep_images: 是否保留图片
    
    Returns:
        str: 过滤后的HTML内容
    """
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # 移除广告和无关元素
        if filter_ads:
            for selector in REMOVE_SELECTORS:
                for element in soup.select(selector):
                    element.decompose()
            
            # 移除包含广告关键词的元素
            for element in soup.find_all(True):
                if element is None:
                    continue
                text = element.get_text().lower()
                classes = ' '.join(element.get('class', []))
                element_id = element.get('id', '')
                
                # 检查类名和ID
                if any(keyword in classes.lower() or keyword in element_id.lower() 
                       for keyword in ['ad', 'ads', 'advertisement', 'sponsored']):
                    element.decompose()
                    continue
                
                # 检查文本内容（只检查小元素，避免误删正文）
                if len(text) < 200:
                    if any(keyword in text for keyword in AD_KEYWORDS):
                        element.decompose()
        
        # 移除包含超链接的元素（更彻底）
        if filter_links:
            # 首先移除常见的链接容器
            link_containers = [
                'nav', 'header', 'footer', 'aside',
                '.nav', '.navigation', '.menu', '.sidebar',
                '.related', '.recommend', '.social-share',
                '[role="navigation"]', '[role="banner"]', '[role="contentinfo"]'
            ]
            
            for selector in link_containers:
                for element in soup.select(selector):
                    element.decompose()
            
            # 移除包含多个链接的父元素（通常是导航栏）
            for element in soup.find_all(True):
                if element is None:
                    continue
                if element.name in ['div', 'section', 'article', 'aside', 'nav']:
                    links = element.find_all('a', recursive=False)
                    # 如果一个元素直接包含多个链接，很可能是导航
                    if len(links) >= 3:
                        # 检查是否是正文容器（正文通常包含大量文本）
                        text_content = element.get_text(strip=True)
                        if len(text_content) < 500:  # 文本少于500字符，可能是导航
                            element.decompose()
                            continue
                    
                    # 检查链接密度（链接数/总文本长度）
                    all_links = element.find_all('a') if element else []
                    if len(all_links) > 0:
                        link_text_length = sum(len(a.get_text(strip=True)) for a in all_links if a)
                        total_text_length = len(text_content)
                        
                        if total_text_length > 0:
                            link_density = link_text_length / total_text_length
                            # 如果链接文本占比超过50%，移除整个元素
                            if link_density > 0.5:
                                element.decompose()
                                continue
            
            # 最后移除剩余的独立链接（保留文本）
            for a in soup.find_all('a'):
                if a is None:
                    continue
                # 只移除链接标签，保留文本
                a.replace_with(a.get_text())
        
        # 移除图片
        if not keep_images:
            for img in soup.find_all('img'):
                img.decompose()
            
            # 也移除图片容器
            for element in soup.find_all(True):
                if element.name in ['figure', 'picture']:
                    element.decompose()
        
        return str(soup)
        
    except Exception as e:
        # 如果过滤失败，返回原始内容
        print(f"内容过滤失败: {e}")
        return html_content


def fetch_with_playwright(url, timeout=60000, wait_strategy="networkidle", wait_time=2,
                          auto_confirm=True, scroll_to_load=False, custom_selector=None,
                          auto_next_page=False, max_pages=10):
    """
    使用 Playwright 抓取页面，支持动态加载内容和自动翻页
    
    Args:
        url: 目标 URL
        timeout: 超时时间（毫秒）
        wait_strategy: 等待策略
        wait_time: 额外等待时间（秒）
        auto_confirm: 是否自动点击确认按钮
        scroll_to_load: 是否滚动页面以触发懒加载
        custom_selector: 自定义等待选择器
        auto_next_page: 是否自动翻页
        max_pages: 最大翻页数
    
    Returns:
        tuple: (html_content, status_code, title, pages_count)
    """
    all_html_content = []
    current_url = url
    pages_count = 0
    
    print(f"[调试] fetch_with_playwright 开始, url={url}, auto_next_page={auto_next_page}, max_pages={max_pages}")
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        page = context.new_page()
        
        try:
            while current_url and pages_count < max_pages:
                pages_count += 1
                
                # 访问页面
                if wait_strategy == "networkidle":
                    page.goto(current_url, timeout=timeout, wait_until="networkidle")
                elif wait_strategy == "load":
                    page.goto(current_url, timeout=timeout, wait_until="load")
                elif wait_strategy == "domcontentloaded":
                    page.goto(current_url, timeout=timeout, wait_until="domcontentloaded")
                elif wait_strategy == "selector" and custom_selector:
                    page.goto(current_url, timeout=timeout, wait_until="domcontentloaded")
                    page.wait_for_selector(custom_selector, timeout=timeout)
                else:
                    page.goto(current_url, timeout=timeout, wait_until="networkidle")
                
                # 自动点击确认按钮
                if auto_confirm:
                    for selector in CONFIRM_SELECTORS:
                        try:
                            btn = page.locator(selector).first
                            if btn.is_visible(timeout=1000):
                                btn.click()
                                page.wait_for_load_state("networkidle", timeout=10000)
                                break
                        except:
                            continue
                
                # 滚动页面以触发懒加载
                if scroll_to_load:
                    for i in range(3):
                        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                        page.wait_for_timeout(1000)
                    page.evaluate("window.scrollTo(0, 0)")
                    page.wait_for_timeout(500)
                    try:
                        page.wait_for_load_state("networkidle", timeout=5000)
                    except:
                        pass
                
                # 额外等待时间
                if wait_time > 0:
                    page.wait_for_timeout(wait_time * 1000)
                
                # 关闭可能存在的弹窗（广告、提示等）
                try:
                    close_btns = [
                        '.modal-mask .close-btn',
                        '.modal .close-btn',
                        '.close-btn',
                        '.modal-close',
                        'button.close',
                        '[class*="close"]',
                    ]
                    for close_selector in close_btns:
                        try:
                            close_btn = page.locator(close_selector).first
                            if close_btn.is_visible(timeout=500):
                                close_btn.click()
                                page.wait_for_timeout(500)
                                print(f"[调试] 已关闭弹窗: {close_selector}")
                                break
                        except:
                            pass
                except Exception as e:
                    print(f"[调试] 关闭弹窗失败: {e}")
                
                # 获取当前页面内容
                html_content = page.content()
                all_html_content.append(html_content)
                
                # 韥找下一页链接
                next_url = None
                if auto_next_page:
                    print(f"[调试] 开始查找下一页， auto_next_page={auto_next_page}")
                    
                    # 先尝试 <a> 标签
                    for selector in NEXT_PAGE_SELECTORS:
                        try:
                            next_btn = page.locator(selector).first
                            if next_btn.is_visible(timeout=500):
                                href = next_btn.get_attribute('href')
                                print(f"[调试] <a>标签 选择器: {selector}, href: {href}")
                                
                                # 处理 JavaScript 链接：直接点击
                                if href and href.startswith('javascript:'):
                                    if href not in ['javascript:void(0)', 'javascript:void(0);', 'javascript:;']:
                                        old_url = page.url
                                        next_btn.click()
                                        page.wait_for_load_state("networkidle", timeout=10000)
                                        new_url = page.url
                                        if new_url != old_url:
                                            next_url = new_url
                                            print(f"[调试] JS链接跳转: {old_url} -> {new_url}")
                                            break
                                        continue
                                
                                # 普通 href 链接
                                if href and href not in ['#', 'javascript:void(0)', 'javascript:;']:
                                    # 构建完整URL
                                    if href.startswith('http'):
                                        next_url = href
                                    elif href.startswith('/'):
                                        from urllib.parse import urljoin
                                        next_url = urljoin(current_url, href)
                                    else:
                                        from urllib.parse import urljoin
                                        next_url = urljoin(current_url, href)
                                    
                                    # 检查是否和当前URL相同（避免死循环）
                                    if next_url == current_url:
                                        next_url = None
                                    print(f"[调试] <a>标签 找到下一页: {next_url}")
                                    break
                        except Exception as e:
                            print(f"[调试] <a>标签 选择器 {selector} 失败: {e}")
                            continue
                    
                    # 如果 <a> 标签没找到，尝试 <button> 标签（Vue/React 单页应用常用）
                    if not next_url:
                        # 方法1: 从页面数据中提取 next_id
                        print(f"[调试] 尝试从页面数据提取 next_id...")
                        try:
                            next_id = page.evaluate('''() => {
                                // 尝试从 __NUXT__ 数据中获取
                                if (window.__NUXT__ && window.__NUXT__.data) {
                                    const data = window.__NUXT__.data;
                                    // 查找 next_id
                                    for (const key in data) {
                                        if (data[key] && typeof data[key] === 'object' && 'next_id' in data[key]) {
                                            return data[key].next_id;
                                        }
                                    }
                                }
                                return null;
                            }''')
                            
                            if next_id:
                                # 从当前URL提取域名
                                from urllib.parse import urlparse
                                parsed = urlparse(current_url)
                                base_url = f"{parsed.scheme}://{parsed.netloc}"
                                next_url = f"{base_url}/novel/read/{next_id}"
                                print(f"[调试] 从页面数据提取到 next_id: {next_id}")
                            else:
                                print(f"[调试] 未找到 next_id，尝试点击按钮...")
                        except Exception as e:
                            print(f"[调试] 提取 next_id 失败: {e}")
                        
                        # 方法2: 如果提取失败，尝试点击按钮
                        if not next_url:
                            button_selectors = [
                                'button:has-text("下一章")',
                                'button:has-text("下一页")',
                                'button:has-text("Next")',
                                'button.nav-button',
                                '.chapter-navigation button:last-child',
                            ]
                            
                            for selector in button_selectors:
                                try:
                                    btn = page.locator(selector).first
                                    if not btn.is_visible(timeout=500):
                                        continue
                                    
                                    print(f"[调试] 找到按钮: {selector}, disabled={btn.is_disabled()}")
                                    
                                    old_url = page.url
                                    old_content = page.content()
                                    old_content_len = len(old_content)
                                    
                                    # 使用 JavaScript 点击
                                    btn.evaluate('el => el.click()')
                                    print(f"[调试] JavaScript 点击已执行")
                                    
                                    # 等待页面变化
                                    for i in range(10):
                                        page.wait_for_timeout(1000)
                                        new_url = page.url
                                        new_content = page.content()
                                        new_content_len = len(new_content)
                                        
                                        if new_url != old_url:
                                            next_url = new_url
                                            print(f"[调试] URL变化: {old_url} -> {new_url}")
                                            break
                                        
                                        content_change = abs(new_content_len - old_content_len) / old_content_len
                                        if content_change > 0.05:
                                            next_url = new_url
                                            print(f"[调试] 内容变化: {old_content_len} -> {new_content_len}")
                                            break
                                    
                                    if next_url:
                                        break
                                except Exception as e:
                                    print(f"[调试] 选择器 {selector} 失败: {e}")
                                    continue
                
                # 如果没有找到下一页，退出循环
                if not next_url:
                    break
                
                current_url = next_url
            
            # 合并所有页面内容
            combined_html = "\n\n<!-- PAGE BREAK -->\n\n".join(all_html_content)
            title = page.title() if pages_count > 0 else ""
            status = 200
            
            return combined_html, status, title, pages_count
            
        finally:
            browser.close()


class WebScraperApp:
    def __init__(self, root):
        self.root = root
        self.root.title("网页抓取工具 - Scrapling 增强版")
        self.root.geometry("800x750")
        
        # URL 输入
        tk.Label(root, text="网址:").pack(anchor=tk.W, padx=10, pady=(10, 0))
        self.url_entry = tk.Entry(root, width=80)
        self.url_entry.pack(padx=10, pady=5, fill=tk.X)
        self.url_entry.insert(0, "https://")
        
        # 模式选择
        mode_frame = tk.Frame(root)
        mode_frame.pack(padx=10, pady=5, fill=tk.X)
        tk.Label(mode_frame, text="抓取模式:").pack(side=tk.LEFT)
        self.mode_var = tk.StringVar(value="dynamic")
        
        tk.Radiobutton(mode_frame, text="快速模式", variable=self.mode_var, value="fast").pack(side=tk.LEFT, padx=5)
        tk.Radiobutton(mode_frame, text="动态模式", variable=self.mode_var, value="dynamic").pack(side=tk.LEFT, padx=5)
        
        if STEALTHY_AVAILABLE:
            tk.Radiobutton(mode_frame, text="隐身模式（最强）", variable=self.mode_var, value="stealthy").pack(side=tk.LEFT, padx=5)
        else:
            tk.Label(mode_frame, text="(隐身模式不可用)", fg="gray").pack(side=tk.LEFT, padx=5)
        
        # 高级选项
        options_frame = tk.LabelFrame(root, text="高级选项", padx=10, pady=5)
        options_frame.pack(padx=10, pady=5, fill=tk.X)
        
        # 第一行：超时和重试
        row1 = tk.Frame(options_frame)
        row1.pack(fill=tk.X, pady=2)
        tk.Label(row1, text="超时(秒):").pack(side=tk.LEFT)
        self.timeout_var = tk.StringVar(value="60")
        tk.Entry(row1, textvariable=self.timeout_var, width=10).pack(side=tk.LEFT, padx=5)
        
        tk.Label(row1, text="重试次数:").pack(side=tk.LEFT, padx=(20, 0))
        self.retry_var = tk.StringVar(value="3")
        tk.Entry(row1, textvariable=self.retry_var, width=10).pack(side=tk.LEFT, padx=5)
        
        # 第二行：等待策略
        row2 = tk.Frame(options_frame)
        row2.pack(fill=tk.X, pady=2)
        tk.Label(row2, text="等待策略:").pack(side=tk.LEFT)
        self.wait_strategy_var = tk.StringVar(value="networkidle")
        
        strategies = [
            ("网络空闲", "networkidle"),
            ("页面加载", "load"),
            ("DOM加载", "domcontentloaded"),
            ("等待元素", "selector"),
        ]
        
        for text, value in strategies:
            tk.Radiobutton(row2, text=text, variable=self.wait_strategy_var, value=value).pack(side=tk.LEFT, padx=3)
        
        # 第三行：自定义选择器
        row3 = tk.Frame(options_frame)
        row3.pack(fill=tk.X, pady=2)
        tk.Label(row3, text="等待选择器:").pack(side=tk.LEFT)
        self.selector_var = tk.StringVar(value="")
        tk.Entry(row3, textvariable=self.selector_var, width=50).pack(side=tk.LEFT, padx=5)
        tk.Label(row3, text="(如: .content, #main)", fg="gray").pack(side=tk.LEFT)
        
        # 第四行：其他选项
        row4 = tk.Frame(options_frame)
        row4.pack(fill=tk.X, pady=2)
        tk.Label(row4, text="额外等待(秒):").pack(side=tk.LEFT)
        self.wait_var = tk.StringVar(value="2")
        tk.Entry(row4, textvariable=self.wait_var, width=10).pack(side=tk.LEFT, padx=5)
        
        self.auto_confirm_var = tk.BooleanVar(value=True)
        tk.Checkbutton(row4, text="自动确认", variable=self.auto_confirm_var).pack(side=tk.LEFT, padx=10)
        
        self.scroll_var = tk.BooleanVar(value=False)
        tk.Checkbutton(row4, text="滚动加载", variable=self.scroll_var).pack(side=tk.LEFT, padx=10)
        
        # 第五行：翻页选项
        row5 = tk.Frame(options_frame)
        row5.pack(fill=tk.X, pady=2)
        self.auto_next_var = tk.BooleanVar(value=True)
        tk.Checkbutton(row5, text="自动翻页", variable=self.auto_next_var).pack(side=tk.LEFT)
        
        tk.Label(row5, text="最大页数:").pack(side=tk.LEFT, padx=(10, 0))
        self.max_pages_var = tk.StringVar(value="10")
        tk.Entry(row5, textvariable=self.max_pages_var, width=10).pack(side=tk.LEFT, padx=5)
        
        tk.Label(row5, text="(0=无限制)", fg="gray").pack(side=tk.LEFT)
        
        # 第六行：内容过滤选项
        row6 = tk.Frame(options_frame)
        row6.pack(fill=tk.X, pady=2)
        self.filter_ads_var = tk.BooleanVar(value=True)
        tk.Checkbutton(row6, text="过滤广告", variable=self.filter_ads_var).pack(side=tk.LEFT)
        
        self.filter_links_var = tk.BooleanVar(value=True)
        tk.Checkbutton(row6, text="移除超链接", variable=self.filter_links_var).pack(side=tk.LEFT, padx=10)
        
        self.keep_images_var = tk.BooleanVar(value=False)
        tk.Checkbutton(row6, text="保留图片", variable=self.keep_images_var).pack(side=tk.LEFT, padx=10)
        
        # 按钮区
        btn_frame = tk.Frame(root)
        btn_frame.pack(pady=10)
        
        self.fetch_btn = tk.Button(btn_frame, text="抓取", command=self.start_fetch, width=15, bg="#4CAF50", fg="white")
        self.fetch_btn.pack(side=tk.LEFT, padx=5)
        
        self.save_btn = tk.Button(btn_frame, text="保存到文件", command=self.save_to_file, width=15)
        self.save_btn.pack(side=tk.LEFT, padx=5)
        
        self.clear_btn = tk.Button(btn_frame, text="清空", command=self.clear_output, width=15)
        self.clear_btn.pack(side=tk.LEFT, padx=5)
        
        # 输出区
        tk.Label(root, text="抓取结果:").pack(anchor=tk.W, padx=10, pady=(10, 0))
        self.output_text = scrolledtext.ScrolledText(root, wrap=tk.WORD, width=80, height=25)
        self.output_text.pack(padx=10, pady=5, fill=tk.BOTH, expand=True)
        
        # 状态栏
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W).pack(fill=tk.X, padx=10, pady=5)
        
        # 存储抓取结果
        self.fetched_content = ""
        self.fetched_url = ""
    
    def start_fetch(self):
        url = self.url_entry.get().strip()
        if not url or url == "https://":
            messagebox.showwarning("警告", "请输入有效的网址")
            return
        
        self.fetch_btn.config(state=tk.DISABLED)
        self.status_var.set("正在抓取...")
        self.output_text.delete(1.0, tk.END)
        
        mode = self.mode_var.get()
        mode_names = {"fast": "快速", "dynamic": "动态", "stealthy": "隐身"}
        auto_next = "已启用" if self.auto_next_var.get() else "已禁用"
        
        self.output_text.insert(tk.END, f"正在抓取: {url}\n")
        self.output_text.insert(tk.END, f"模式: {mode_names.get(mode, mode)} | 自动翻页: {auto_next}\n")
        self.output_text.insert(tk.END, "请稍候...\n\n")
        
        # 在后台线程执行
        thread = threading.Thread(target=self.fetch_url, args=(url,))
        thread.daemon = True
        thread.start()
    
    def fetch_url(self, url):
        try:
            mode = self.mode_var.get()
            timeout = int(self.timeout_var.get())
            retries = int(self.retry_var.get())
            wait_time = int(self.wait_var.get())
            wait_strategy = self.wait_strategy_var.get()
            custom_selector = self.selector_var.get().strip()
            auto_confirm = self.auto_confirm_var.get()
            scroll_to_load = self.scroll_var.get()
            auto_next_page = self.auto_next_var.get()
            max_pages = int(self.max_pages_var.get())
            
            # 重试机制
            print(f"[调试] 开始抓取, mode={mode}, auto_next_page={auto_next_page}, max_pages={max_pages}")
            for attempt in range(retries):
                try:
                    if attempt > 0:
                        self.root.after(0, lambda a=attempt: self.output_text.insert(tk.END, f"\n第 {a+1} 次重试...\n"))
                    
                    html_content = ""
                    status = 0
                    title = ""
                    pages_count = 1
                    
                    # 根据模式选择抓取方式
                    if mode == "dynamic":
                        # 动态模式：使用 Playwright，支持所有高级功能
                        html_content, status, title, pages_count = fetch_with_playwright(
                            url,
                            timeout=timeout * 1000,
                            wait_strategy=wait_strategy,
                            wait_time=wait_time,
                            auto_confirm=auto_confirm,
                            scroll_to_load=scroll_to_load,
                            custom_selector=custom_selector if wait_strategy == "selector" else None,
                            auto_next_page=auto_next_page,
                            max_pages=max_pages if max_pages > 0 else 999
                        )
                        
                    elif mode == "stealthy" and STEALTHY_AVAILABLE:
                        fetcher = StealthyFetcher()
                        page = fetcher.fetch(url)
                        status = page.status if hasattr(page, 'status') else 200
                        html_content = page.html_content if hasattr(page, 'html_content') else ""
                        title = page.title if hasattr(page, 'title') else ""
                        
                    else:
                        fetcher = Fetcher()
                        page = fetcher.get(url)
                        status = page.status if hasattr(page, 'status') else 200
                        html_content = page.html_content if hasattr(page, 'html_content') else (page.html if hasattr(page, 'html') else "")
                        title = page.title if hasattr(page, 'title') else ""
                    
                    # 检测是否被拦截
                    if len(html_content) < 1000 and ("Access disabled" in html_content or "Cloudflare" in html_content):
                        raise Exception("检测到反爬拦截，建议使用动态模式")
                    
                    # 成功，跳出重试循环
                    break
                    
                except Exception as e:
                    last_error = str(e)
                    if attempt == retries - 1:
                        raise Exception(last_error)
                    continue
            
            # 应用内容过滤
            filter_ads = self.filter_ads_var.get()
            filter_links = self.filter_links_var.get()
            keep_images = self.keep_images_var.get()
            
            if filter_ads or filter_links or not keep_images:
                html_content = filter_html_content(
                    html_content,
                    filter_ads=filter_ads,
                    filter_links=filter_links,
                    keep_images=keep_images
                )
            
            # 转换为 Markdown
            h = html2text.HTML2Text()
            h.ignore_links = not filter_links  # 如果要移除链接，则忽略
            h.ignore_images = not keep_images  # 如果不保留图片，则忽略
            h.body_width = 0
            content = h.handle(html_content)
            
            # 保存结果
            mode_names = {"fast": "快速模式", "dynamic": "动态模式", "stealthy": "隐身模式"}
            strategy_names = {
                "networkidle": "网络空闲",
                "load": "页面加载",
                "domcontentloaded": "DOM加载",
                "selector": "等待选择器"
            }
            
            self.fetched_url = url
            self.fetched_content = f"URL: {url}\n"
            self.fetched_content += f"状态码: {status}\n"
            self.fetched_content += f"标题: {title}\n"
            self.fetched_content += f"抓取模式: {mode_names.get(mode, mode)}\n"
            self.fetched_content += f"等待策略: {strategy_names.get(wait_strategy, wait_strategy)}\n"
            self.fetched_content += f"抓取页数: {pages_count}\n"
            self.fetched_content += f"内容长度: {len(html_content)} 字节\n"
            self.fetched_content += f"自动确认: {'是' if auto_confirm else '否'}\n"
            self.fetched_content += f"自动翻页: {'是' if auto_next_page else '否'}\n"
            self.fetched_content += f"抓取时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            self.fetched_content += "=" * 50 + "\n\n"
            self.fetched_content += content
            
            # 更新 UI
            self.root.after(0, self.fetch_success)
            
        except Exception as e:
            error_msg = str(e)
            self.root.after(0, lambda msg=error_msg: self.fetch_error(msg))
    
    def fetch_success(self):
        self.output_text.delete(1.0, tk.END)
        self.output_text.insert(tk.END, self.fetched_content)
        self.status_var.set("✓ 抓取完成")
        self.fetch_btn.config(state=tk.NORMAL)
    
    def fetch_error(self, error_msg):
        self.output_text.insert(tk.END, f"\n✗ 抓取失败: {error_msg}")
        self.status_var.set("✗ 抓取失败")
        self.fetch_btn.config(state=tk.NORMAL)
    
    def save_to_file(self):
        if not self.fetched_content:
            messagebox.showwarning("警告", "没有可保存的内容，请先抓取网页")
            return
        
        default_name = f"scraped_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        
        file_path = filedialog.asksaveasfilename(
            defaultextension=".md",
            filetypes=[("Markdown 文件", "*.md"), ("文本文件", "*.txt"), ("所有文件", "*.*")],
            initialfile=default_name
        )
        
        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(self.fetched_content)
                messagebox.showinfo("成功", f"已保存到: {file_path}")
                self.status_var.set(f"✓ 已保存: {os.path.basename(file_path)}")
            except Exception as e:
                messagebox.showerror("错误", f"保存失败: {e}")
    
    def clear_output(self):
        self.output_text.delete(1.0, tk.END)
        self.fetched_content = ""
        self.fetched_url = ""
        self.status_var.set("已清空")


if __name__ == "__main__":
    root = tk.Tk()
    app = WebScraperApp(root)
    root.mainloop()
