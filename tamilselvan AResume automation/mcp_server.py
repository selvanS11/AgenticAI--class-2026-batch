import json
import os
import sys
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright, Browser, BrowserContext
from urllib.parse import quote_plus

# Windows fix
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

PORT = 8765

# Use a CLEAN profile for automation
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHROME_PATH = os.path.join(BASE_DIR, "AutomationProfile")


def get_profile_dir(channel: str) -> str:
    profile_path = os.path.join(BASE_DIR, "AutomationProfile")
    os.makedirs(profile_path, exist_ok=True)
    return profile_path

# -- Global browser state --
_playwright  = None
_browser     = None
_context     = None
_page        = None
_browser_lock = threading.Lock()
_current_channel = None
_browser_executor = ThreadPoolExecutor(max_workers=1)


def run_in_browser_thread(fn, *args, **kwargs):
    future = _browser_executor.submit(fn, *args, **kwargs)
    return future.result()


def get_page(channel: str = "chrome"):
    global _playwright, _browser, _context, _page, _current_channel
    with _browser_lock:
        if _current_channel and _current_channel != channel:
            close_browser()
        
        if _context is None or _page is None:
            _playwright      = sync_playwright().start()
            _current_channel = channel
            user_data_dir = get_profile_dir(channel)
            print(f"[MCP] Using profile: {user_data_dir}")

            _context = _playwright.chromium.launch_persistent_context(
                user_data_dir = user_data_dir,
                headless      = False,
                channel       = channel,
                args          = [
                    "--disable-blink-features=AutomationControlled",
                    "--start-maximized",
                ],
                viewport      = {"width": 1280, "height": 720},
            )
            
            if _context.pages:
                _page = _context.pages[0]
            else:
                _page = _context.new_page()
            
            _page.set_default_timeout(30000)
            
            try:
                _page.goto("https://www.google.com", wait_until="load", timeout=30000)
                _page.wait_for_timeout(1000)
                print("[MCP] Browser initialized successfully!")
            except Exception as e:
                print(f"[MCP] Warning: Initial navigation failed: {e}")
            
        return _page


def close_browser():
    global _playwright, _browser, _context, _page, _current_channel
    with _browser_lock:
        if _context:
            try: _context.close()
            except: pass
        if _browser:
            try: _browser.close()
            except: pass
        if _playwright:
            try: _playwright.stop()
            except: pass
        _context = _page = _playwright = _browser = None
        _current_channel = None


# -- Tool functions --

def tool_check_login(channel: str = "chrome") -> dict:
    def _impl():
        try:
            page = get_page(channel)
            page.evaluate("window.location.href = 'https://www.linkedin.com/feed/'")
            page.wait_for_timeout(5000)
            logged_in = _is_linkedin_logged_in(page)
            return {"logged_in": logged_in, "url": page.url}
        except Exception as e:
            return {"logged_in": False, "error": str(e)}
    return run_in_browser_thread(_impl)

# (Other tool functions like login_google, open_login_page remain same...)

def tool_search_jobs_combined(query: str, location: str, platform: str = "both", channel: str = "chrome") -> dict:
    def _impl():
        page = get_page(channel)
        return _search_linkedin_jobs(page, query, location)
    return run_in_browser_thread(_impl)


def _is_linkedin_logged_in(page) -> bool:
    """Conservative login check for LinkedIn."""
    try:
        url = (page.url or "").lower()

        if "linkedin.com/login" in url:
            return False

        # Logged-in areas usually include these paths/elements
        if any(path in url for path in ["/feed", "/in/", "/jobs/", "/mynetwork/"]):
            # If sign-in CTA is clearly visible, treat as logged-out
            signin = page.locator("a.nav__button-secondary, a[href*='/login']").first
            try:
                if signin.is_visible(timeout=1500):
                    return False
            except Exception:
                pass
            return True

        return False
    except Exception:
        return False

def _search_linkedin_jobs(page, query: str, location: str) -> dict:
    try:
        if not query or not query.strip() or not location or not location.strip():
            return {"jobs": [], "error": "Please provide both query and location."}

        url = f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(query)}&location={quote_plus(location)}&f_AL=true"
        print(f"[DEBUG] Navigating to: {url}")
        page.evaluate(f"window.location.href = '{url}'")
        page.wait_for_timeout(8000)  # Increased wait time

        if not _is_linkedin_logged_in(page):
            return {"jobs": [], "error": "NOT_LOGGED_IN: Please login to LinkedIn and try again."}

        # Scroll to load jobs
        page.mouse.wheel(0, 1000)
        page.wait_for_timeout(3000)
        page.mouse.wheel(0, 1000)
        page.wait_for_timeout(2000)

        # Try multiple selectors for job cards
        card_selectors = [
            "ul.scaffold-layout__list-container li",
            "li.jobs-search-results__list-item",
            ".job-card-container",
            ".job-card-list",
            "div.jobs-search-results-list > ul > li",
            "li[data-occludable-job-id]"
        ]
        
        cards_locator = None
        card_count = 0
        
        for selector in card_selectors:
            try:
                loc = page.locator(selector)
                count = loc.count()
                print(f"[DEBUG] Selector '{selector}' found {count} cards")
                if count > 0:
                    cards_locator = loc
                    card_count = count
                    break
            except Exception as e:
                print(f"[DEBUG] Selector '{selector}' failed: {e}")
                continue

        if card_count == 0:
            # Take screenshot for debugging
            try:
                screenshot_path = os.path.join(BASE_DIR, "linkedin_debug.png")
                page.screenshot(path=screenshot_path)
                print(f"[DEBUG] Screenshot saved to: {screenshot_path}")
            except: pass
            return {"jobs": [], "error": "No job cards found. LinkedIn page structure may have changed. Check linkedin_debug.png for details."}

        print(f"[DEBUG] Found {card_count} job cards, processing...")
        jobs = []

        for i in range(min(card_count, 15)):
            if len(jobs) >= 3: break
            try:
                card = cards_locator.nth(i)
                
                # Click card to load details
                try:
                    card.click(timeout=3000)
                    page.wait_for_timeout(2000)
                except Exception as e:
                    print(f"[DEBUG] Card {i} click failed: {e}")
                    continue

                # Try multiple selectors for title
                title = ""
                title_selectors = [
                    "a.job-card-list__title",
                    ".job-card-list__title--link",
                    ".job-card-container__link",
                    "a.job-card-container__link",
                    ".artdeco-entity-lockup__title"
                ]
                for sel in title_selectors:
                    try:
                        title = card.locator(sel).first.inner_text(timeout=2000).strip()
                        if title: break
                    except: continue
                
                if not title:
                    print(f"[DEBUG] Card {i}: No title found, skipping")
                    continue

                # Try multiple selectors for company
                company = ""
                company_selectors = [
                    ".job-card-container__primary-description",
                    ".artdeco-entity-lockup__subtitle",
                    ".job-card-container__company-name",
                    ".job-card-container__subtitle"
                ]
                for sel in company_selectors:
                    try:
                        company = card.locator(sel).first.inner_text(timeout=2000).strip()
                        if company: break
                    except: continue

                # Get link
                link = ""
                try:
                    link = card.locator("a").first.get_attribute("href") or ""
                    if link and not link.startswith("http"): 
                        link = "https://www.linkedin.com" + link
                except: pass

                # Get description from right panel
                description = ""
                desc_selectors = [
                    ".jobs-description__content",
                    ".jobs-box__html-content",
                    "#job-details",
                    ".jobs-description-content__text"
                ]
                for sel in desc_selectors:
                    try:
                        description = page.locator(sel).first.inner_text(timeout=3000).strip()[:800]
                        if description: break
                    except: continue

                # Get posted date
                posted = "N/A"
                posted_selectors = [
                    ".jobs-unified-top-card__posted-date",
                    ".job-details-jobs-unified-top-card__tertiary-description",
                    ".jobs-unified-top-card__subtitle-secondary-grouping"
                ]
                for sel in posted_selectors:
                    try:
                        posted = page.locator(sel).first.inner_text(timeout=2000).strip()
                        if posted: break
                    except: continue

                # Check Easy Apply
                easy_apply = False
                try:
                    easy_apply = page.locator("button:has-text('Easy Apply'), button[aria-label*='Easy Apply']").first.is_visible(timeout=1500)
                except: pass

                print(f"[DEBUG] Card {i}: {title} at {company}")
                jobs.append({
                    "title": title, 
                    "company": company, 
                    "description": description, 
                    "posted": posted, 
                    "link": link, 
                    "easy_apply": easy_apply
                })
                
            except Exception as e:
                print(f"[DEBUG] Card {i} error: {e}")
                continue
        
        print(f"[DEBUG] Successfully extracted {len(jobs)} jobs")
        return {"jobs": jobs, "count": len(jobs)}
        
    except Exception as e:
        print(f"[DEBUG] Fatal error in _search_linkedin_jobs: {e}")
        return {"jobs": [], "error": str(e)}

def tool_apply_job(job_link: str, user_data: dict, channel: str = "chrome") -> dict:
    def _impl():
        try:
            page = get_page(channel)
            page.evaluate(f"window.location.href = '{job_link}'")
            page.wait_for_timeout(5000)

            # --- UPDATED SELECTORS LIST ---
            apply_btn = None
            selectors = [
                "button:has(span.artdeco-button__text:has-text('Easy Apply'))", # Priority: Specific span
                "button.jobs-apply-button",
                "button:has-text('Easy Apply')",
                "button[aria-label*='Easy Apply']",
                ".jobs-apply-button"
            ]
            # ------------------------------
            
            for selector in selectors:
                try:
                    btn = page.locator(selector).first
                    if btn.is_visible(timeout=2000):
                        apply_btn = btn
                        break
                except: continue
            
            if not apply_btn:
                return {"status": "no_easy_apply", "message": "No Easy Apply button found."}

            apply_btn.click()
            page.wait_for_timeout(4000)
            
            fields_filled = []
            fields_needed = []

            # Detect fields
            all_inputs = page.locator("input, textarea, select").all()
            for inp in all_inputs:
                try:
                    if not inp.is_visible(timeout=500): continue
                    field_id = inp.get_attribute("id") or ""
                    field_label = (inp.get_attribute("aria-label") or inp.get_attribute("placeholder") or "").lower()
                    
                    # Simple Auto-fill logic
                    if ("phone" in field_label or "mobile" in field_label) and user_data.get("phone"):
                        inp.fill(user_data["phone"])
                        fields_filled.append("Phone")
                    elif "email" in field_label and user_data.get("email"):
                        inp.fill(user_data["email"])
                        fields_filled.append("Email")
                except: continue

            # Handle Next/Submit
            try:
                next_btn = page.locator("button:has-text('Next'), button:has-text('Continue'), button:has-text('Review')").first
                if next_btn.is_visible(timeout=2000):
                    next_btn.click()
                    page.wait_for_timeout(2000)
            except: pass

            return {"status": "needs_review", "fields_filled": fields_filled, "message": "Form handled. Please check browser."}

        except Exception as e:
            return {"status": "error", "message": str(e)}

    return run_in_browser_thread(_impl)

# (Rest of the boilerplate HTTP server code remains the same...)
def tool_goto_url(url: str, channel: str = "chrome") -> dict:
    def _impl():
        try:
            page = get_page(channel)
            page.goto(url, wait_until="domcontentloaded", timeout=15000)
            return {"success": True, "url": page.url, "title": page.title()}
        except Exception as e:
            return {"success": False, "error": str(e)}
    return run_in_browser_thread(_impl)

def tool_close_browser() -> dict:
    def _impl():
        close_browser()
        return {"success": True, "message": "Browser closed."}
    return run_in_browser_thread(_impl)

TOOLS = {
    "check_login": tool_check_login,
    "search_jobs": tool_search_jobs_combined,
    "search_jobs_combined": tool_search_jobs_combined,
    "apply_job": tool_apply_job,
    "goto_url": tool_goto_url,
    "close_browser": tool_close_browser,
}

class MCPHandler(BaseHTTPRequestHandler):
    def send_json(self, data: dict, status: int = 200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        path = urlparse(self.path).path.lstrip("/")
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        params = json.loads(body) if body else {}
        if path in TOOLS:
            result = TOOLS[path](**params)
            self.send_json(result)
        else:
            self.send_json({"error": f"Unknown tool: {path}"}, status=404)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            self.send_json({"status": "ok", "service": "mcp_server"})
        else:
            self.send_json({"error": "Not Found"}, status=404)

if __name__ == "__main__":
    server = HTTPServer(("localhost", PORT), MCPHandler)
    print(f"MCP Server running on http://localhost:{PORT}")
    server.serve_forever()