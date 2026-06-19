"""
Login to LinkedIn in AutomationProfile (same as MCP server uses)
"""
import sys
import asyncio
import io
from playwright.sync_api import sync_playwright
import os

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

# Use the SAME profile as MCP server
PROFILE_PATH = os.path.join(os.getcwd(), "AutomationProfile")

print("=" * 60)
print("LinkedIn Login - AutomationProfile")
print("=" * 60)

os.makedirs(PROFILE_PATH, exist_ok=True)

try:
    playwright = sync_playwright().start()
    
    print(f"\nUsing profile: {PROFILE_PATH}")
    print("Launching Chrome...")
    
    context = playwright.chromium.launch_persistent_context(
        user_data_dir=PROFILE_PATH,
        headless=False,
        channel="chrome",
        args=["--start-maximized"],
    )
    
    print("✓ Chrome launched!")
    
    page = context.pages[0] if context.pages else context.new_page()
    
    # Go to Google first
    print("\nGoing to Google...")
    page.goto("https://www.google.com", timeout=30000)
    print(f"✓ At: {page.url}")
    page.wait_for_timeout(1000)
    
    # Use JavaScript to navigate to LinkedIn
    print("\nNavigating to LinkedIn...")
    page.evaluate("window.location.href = 'https://www.linkedin.com/feed/'")
    page.wait_for_timeout(5000)
    
    print(f"Current URL: {page.url}")
    
    if "login" in page.url.lower() or "authwall" in page.url.lower():
        print("\n⚠️  NOT logged in - Please login now in the browser")
        input("\nPress Enter AFTER you've logged in...")
        
        # Check again
        page.evaluate("window.location.href = 'https://www.linkedin.com/feed/'")
        page.wait_for_timeout(3000)
        
        if "feed" in page.url.lower():
            print("\n✓✓✓ LOGIN SUCCESSFUL! ✓✓✓")
            print("Your login is now saved in AutomationProfile")
            print("The MCP server will use this login!")
        else:
            print("\n❌ Still not logged in")
    else:
        print("\n✓✓✓ ALREADY LOGGED IN! ✓✓✓")
        print("The MCP server will detect this login!")
    
    print("\nPress Enter to close browser...")
    input()
    
    context.close()
    playwright.stop()
    print("Done! Your login is saved.")
    
except Exception as e:
    print(f"\n❌ ERROR: {e}")
    import traceback
    traceback.print_exc()
