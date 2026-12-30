"""Thai / English.

Templates are written in English. When a visitor picks Thai, every page is
translated just before it is sent: each piece of UI text (and placeholder,
aria-label, alt, title, confirm text) is looked up here. Text people typed
(look titles, piece names, bios) is never in this table, so it stays as typed.

Add a phrase: put the English on the left exactly as it shows on the page.
Phrases with numbers or names go in PATTERNS.
"""
import json
import re

from flask import g, request

LANGS = ("th", "en")
COOKIE = "lang"

OCCASIONS = {
    "Formal / wedding": "ทางการ / งานแต่ง", "Concert / themed": "คอนเสิร์ต / งานธีม", "Cafe / hangout": "คาเฟ่ / เที่ยวเล่น",
    "Date": "เดต", "Interview": "สัมภาษณ์งาน", "Work": "ทำงาน", "Party": "ปาร์ตี้", "Concert": "คอนเสิร์ต", "Cafe": "คาเฟ่",
}
STYLES = {"Minimal": "มินิมอล", "Street": "สตรีท", "Korean": "สไตล์เกาหลี", "Vintage": "วินเทจ", "Smart casual": "สมาร์ทแคชวล",
          "Casual": "ใส่สบาย", "Sweet": "สายหวาน", "Sporty": "สปอร์ต", "Old money": "Old money (หรูเรียบ)",
          "Free size": "ฟรีไซส์"}

TH = {
    **OCCASIONS, **STYLES,
    # ---- header, menu, footer, bottom bar
    "Discover": "ค้นหาลุค", "Taenglook · Outfit ideas with shop links": "Taenglook · ไอเดียแต่งตัวพร้อมลิงก์ร้าน", "Swipe to choose": "ปัดเลือกลุค", "Saved": "ที่บันทึกไว้", "Admin": "แอดมิน",
    "Search looks": "ค้นหาลุค", "Log in": "เข้าสู่ระบบ", "Log out": "ออกจากระบบ", "Sign up": "สมัครสมาชิก",
    "Post a look": "โพสต์ลุค", "Account menu": "เมนูบัญชี", "Signed in as": "เข้าสู่ระบบเป็น", "My page": "หน้าของฉัน",
    "My posts": "โพสต์ของฉัน", "Edit profile": "แก้ไขโปรไฟล์", "Security": "ความปลอดภัย", "Admin dashboard": "แดชบอร์ดแอดมิน",
    "Swipe": "ปัดเลือก", "Post": "โพสต์", "Me": "ฉัน", "Main": "เมนูหลัก", "Close": "ปิด", "Dismiss": "ปิด",
    "Search: minimal interview outfit under ฿1,000": "ค้นหา: ชุดสัมภาษณ์งานมินิมอล ไม่เกิน ฿1,000",
    "Search: minimal interview under ฿1,000": "ค้นหา: ชุดสัมภาษณ์งาน ไม่เกิน ฿1,000",
    "Taenglook · a student project by KamLangSang Studio": "Taenglook · โปรเจกต์นักศึกษาโดย KamLangSang Studio",
    "Poster policy": "นโยบายคนโพสต์", "Shop links and earnings shown here are demo data.": "ลิงก์ร้านและรายได้ในเว็บนี้เป็นข้อมูลตัวอย่าง",
    "Log in to save this look": "เข้าสู่ระบบเพื่อบันทึกลุคนี้",
    "Browsing stays free. You only need an account to save, post, swipe and report.":
        "ดูลุคได้ฟรีเสมอ ต้องมีบัญชีแค่ตอนบันทึก โพสต์ หรือรายงานเท่านั้น",
    "Email": "อีเมล", "Password": "รหัสผ่าน", "or": "หรือ", "Continue with Google": "ดำเนินการต่อด้วย Google",
    "New here?": "เพิ่งมาครั้งแรก?", "Not now, keep browsing": "ไว้ก่อน ดูลุคต่อ",
    # ---- retro desktop (home page)
    "Get dressed": "เริ่มแต่งตัว",
    "The getting-dressed program": "โปรแกรมช่วยแต่งตัว",
    "Wardrobe": "ตู้เสื้อผ้า", "Where to buy": "พิกัดทุกชิ้น", "Budget check": "เช็กงบ",
    "We noticed you've been standing at the wardrobe for 20 minutes": "ตรวจพบว่ายืนหน้าตู้มาแล้ว 20 นาที",
    "Out of a ฿1,500 budget": "ใช้ไปจากงบ ฿1,500", "See this look": "ดูชุดนี้", "Another one": "สุ่มใหม่",
    # ---- feed / filters
    "All": "ทั้งหมด", "Every look shows its shop links and total price.": "ทุกลุคมีลิงก์ร้านและราคารวมให้ครบ",
    "Filter looks": "กรองลุค", "Clear all": "ล้างทั้งหมด", "Occasion": "โอกาส", "Style": "สไตล์", "Total budget": "งบรวม",
    "Under ฿500": "ไม่เกิน ฿500", "Shop on": "ร้านค้า", "Only verified links": "เฉพาะลิงก์ที่ตรวจแล้ว",
    "Show looks": "แสดงลุค", "All looks": "ลุคทั้งหมด", "Sort": "เรียง", "Sort: Most saved": "เรียง: บันทึกมากสุด",
    "Sort: Newest": "เรียง: ใหม่สุด", "Sort: Random": "เรียง: สุ่ม", "Random": "สุ่ม", "Sort: Lowest total": "เรียง: ราคารวมถูกสุด", "Most saved": "บันทึกมากสุด",
    "Newest": "ใหม่สุด", "Lowest total": "ราคารวมถูกสุด", "Verified": "ตรวจแล้ว", "Show more looks": "ดูลุคเพิ่ม",
    "Active filters": "ตัวกรองที่ใช้อยู่", "Results": "ผลการค้นหา", "No looks match all of these": "ไม่มีลุคที่ตรงกับทุกเงื่อนไข",
    "Try a higher budget or remove a filter.": "ลองเพิ่มงบ หรือเอาตัวกรองออกบางอัน", "Clear filters": "ล้างตัวกรอง",
    "Any": "ไม่จำกัด", "Budget": "งบ", "Filters": "ตัวกรอง", "Apply": "ใช้ตัวกรอง",
    # ---- look page
    "Save look": "บันทึกลุค", "Saved look": "บันทึกแล้ว", "Share": "แชร์", "Report": "รายงาน", "Edit": "แก้ไข",
    "Pieces in this look": "ชิ้นในลุคนี้", "Shop": "ซื้อ", "Not checked yet": "ยังไม่ได้ตรวจ", "One size": "ไซส์เดียว",
    "Breadcrumb": "เส้นทาง", "Photos": "รูป", "Affiliate": "Affiliate", "Link broken": "ลิงก์เสีย", "Rejected": "ไม่ผ่าน",
    "Report this look": "รายงานลุคนี้", "What's wrong?": "มีปัญหาอะไร?", "Send report": "ส่งรายงาน", "Cancel": "ยกเลิก",
    "A link is broken or looks unsafe": "ลิงก์เสียหรือดูไม่ปลอดภัย", "Wrong price or size": "ราคาหรือไซส์ไม่ตรง",
    "Photo doesn't match the items": "รูปไม่ตรงกับสินค้า", "Not my photo / copied": "ไม่ใช่รูปของคนโพสต์ / ก๊อปมา",
    "Something else": "อย่างอื่น", "Details (optional)": "รายละเอียด (ไม่บังคับ)", "Link copied": "คัดลอกลิงก์แล้ว",
    "This look is hidden.": "ลุคนี้ถูกซ่อนอยู่", "This look was removed.": "ลุคนี้ถูกลบแล้ว",
    "This is a draft. Only you can see it.": "นี่เป็นดราฟต์ มีแค่คุณที่เห็น",
    # ---- swipe
    "Can't decide? Pick what it's for.": "เลือกไม่ถูก? บอกมาว่าจะใส่ไปไหน",
    "Like the looks you'd wear and skip the rest. Then compare your favourites side by side, with the total price for each.":
        "กดชอบลุคที่อยากใส่ ปัดข้ามที่ไม่ใช่ แล้วเอาลุคที่ชอบมาเทียบกันพร้อมราคารวม",
    "Budget (optional)": "งบ (ไม่บังคับ)", "Start swiping": "เริ่มปัด", "Any budget ·": "งบไม่จำกัด ·", "liked": "ที่ชอบ",
    "You'll need to log in so we can keep your likes.": "ต้องเข้าสู่ระบบก่อน เราถึงจะเก็บลุคที่ชอบไว้ให้ได้",
    "That's every look": "ดูครบทุกลุคแล้ว", "Compare the ones you liked, or try another occasion.": "เอาลุคที่ชอบมาเทียบกัน หรือลองโอกาสอื่น",
    "Compare liked looks": "เทียบลุคที่ชอบ", "Change category": "เปลี่ยนหมวด", "Swipe right to like, left to skip": "ปัดขวาชอบ ปัดซ้ายข้าม",
    "skip": "ข้าม", "like": "ชอบ", "undo": "ย้อน", "Skip": "ข้าม", "Undo": "ย้อนกลับ", "Like": "ชอบ",
    "Liked so far": "ที่ชอบตอนนี้", "Compare": "เทียบ", "looks": "ลุค",
    # ---- compare
    "Sort: lowest total": "เรียง: ราคารวมถูกสุด", "Pieces": "ชิ้น", "Sizes": "ไซส์", "Shops": "ร้าน", "Keep": "เก็บ",
    "Drop": "ตัดออก", "Look": "ลุค", "Total price": "ราคารวม", "Verified links": "ลิงก์ที่ตรวจแล้ว", "Decision": "ตัดสินใจ",
    "Log in to save": "เข้าสู่ระบบเพื่อบันทึก", "Save kept looks": "บันทึกลุคที่เก็บไว้", "Mixed occasions": "หลายโอกาส",
    # ---- saved
    "Saved looks": "ลุคที่บันทึกไว้", "Select to compare": "เลือกเพื่อเทียบ", "Cancel selection": "ยกเลิกการเลือก",
    "Compare side by side": "เทียบกันแบบเคียงข้าง", "Pick 2 to 4 looks to compare their totals, sizes and shops.":
        "เลือก 2–4 ลุคเพื่อเทียบราคารวม ไซส์ และร้าน",
    "No saved looks yet": "ยังไม่มีลุคที่บันทึกไว้", "Tap the heart on any look to keep it here.": "กดรูปหัวใจที่ลุคไหนก็ได้ เพื่อเก็บไว้ที่นี่",
    "Browse looks": "ไปดูลุค",
    # ---- policy
    "How posting and earnings work": "วิธีโพสต์และการแบ่งรายได้",
    "Please read this before your first post. It explains how shop links work here and how we share the money they make.":
        "อ่านก่อนโพสต์ครั้งแรกนะ หน้านี้อธิบายว่าลิงก์ร้านในเว็บทำงานยังไง และเราแบ่งรายได้จากลิงก์ยังไง",
    "1. Your links become our affiliate links": "1. ลิงก์ของคุณจะถูกเปลี่ยนเป็นลิงก์ affiliate ของเว็บ",
    "Paste the normal product link (open the item in the shop app and copy its address). When you post, we change it into Taenglook' own affiliate link. Short or affiliate links from your own account are not allowed, because the shops' rules don't let us place other people's affiliate links on our site.":
        "วางลิงก์สินค้าปกติ (เปิดสินค้าในแอปร้านแล้วกดแชร์ หรือคัดลอกลิงก์) ตอนโพสต์ เราจะเปลี่ยนเป็นลิงก์ affiliate ของ Taenglook เอง ส่วนลิงก์ affiliate จากบัญชีของคุณเองใช้ไม่ได้ เพราะกฎของร้านไม่อนุญาตให้เราวางลิงก์ affiliate ของคนอื่นบนเว็บ",
    "2. How the commission is split": "2. แบ่งค่าคอมมิชชันยังไง", "you, the poster": "คุณ คนโพสต์",
    "3. Only real, completed orders count": "3. นับเฉพาะออเดอร์จริงที่สำเร็จแล้ว",
    "Earnings count only after the shop confirms the order. If an order is cancelled, returned or refunded, its commission is removed.":
        "รายได้นับหลังจากร้านยืนยันออเดอร์แล้วเท่านั้น ถ้าออเดอร์ถูกยกเลิก คืนสินค้า หรือคืนเงิน ค่าคอมของออเดอร์นั้นจะถูกหักออก",
    "The shop decides its commission rate and may change it. We pass on what the shop actually pays us.":
        "ร้านเป็นคนกำหนดอัตราค่าคอม และเปลี่ยนได้ เราแบ่งจากยอดที่ร้านจ่ายให้เราจริง",
    "Numbers on": "ตัวเลขใน", "are estimates until the shop pays us.": "เป็นตัวเลขประมาณ จนกว่าร้านจะจ่ายให้เราจริง",
    "4. Things that end your earnings": "4. สิ่งที่ทำให้หมดสิทธิ์รับรายได้",
    "Buying through your own look's links, asking friends to buy just to earn, or any fake order.":
        "ซื้อผ่านลิงก์ในลุคของตัวเอง ขอให้เพื่อนซื้อเพื่อปั่นรายได้ หรือออเดอร์ปลอมทุกแบบ",
    "Photos that aren't yours, or links that don't go to the item in the photo.": "ใช้รูปที่ไม่ใช่ของตัวเอง หรือลิงก์ที่ไม่ตรงกับสินค้าในรูป",
    "If we find these, we can hide the look, cancel its earnings and close the account.":
        "ถ้าเจอ เราซ่อนลุค ยกเลิกรายได้ และปิดบัญชีได้",
    "5. Getting paid": "5. การรับเงิน", "Add your payout account on": "เพิ่มบัญชีรับเงินได้ที่",
    ". We pay your share after the shop pays us. Shops usually take one to two months. During the class project, earnings shown are demo numbers and no money is paid.":
        " เราจ่ายส่วนแบ่งหลังจากร้านจ่ายให้เรา ปกติใช้เวลา 1–2 เดือน ช่วงที่เป็นโปรเจกต์ในวิชา รายได้ที่แสดงเป็นตัวเลขตัวอย่าง ยังไม่มีการจ่ายเงินจริง",
    "6. Changes": "6. การเปลี่ยนแปลง",
    "If this policy changes, we'll ask you to read and accept it again before your next post. You can delete your looks at any time from":
        "ถ้านโยบายนี้เปลี่ยน เราจะให้อ่านและกดยอมรับใหม่ก่อนโพสต์ครั้งถัดไป และคุณลบลุคของตัวเองได้ตลอดที่",
    "Agree and continue": "ยอมรับและไปต่อ", "Not now": "ไว้ก่อน", "to accept and start posting.": "เพื่อกดยอมรับและเริ่มโพสต์",
    "You accepted this policy.": "คุณยอมรับนโยบายนี้แล้ว",
    # ---- auth
    "Log in with Google": "เข้าสู่ระบบด้วย Google", "or use your email": "หรือใช้อีเมล",
    "Passwords are stored only as a salted hash. Sessions end after 30 minutes without activity.":
        "รหัสผ่านเก็บแบบ hash เท่านั้น และระบบจะออกจากระบบให้เองถ้าไม่ได้ใช้งาน 30 นาที",
    "Create an account": "สร้างบัญชี", "Sign up with Google": "สมัครด้วย Google",
    "No password needed. We use your Google name and verified email.": "ไม่ต้องตั้งรหัสผ่าน เราใช้ชื่อและอีเมลที่ยืนยันแล้วจาก Google",
    "Display name": "ชื่อที่แสดง", "Shown on your looks, e.g. Mint": "แสดงบนลุคของคุณ เช่น มิ้นท์", "Username": "ชื่อผู้ใช้",
    "Your @handle: a–z, 0–9, dot or underscore": "@ของคุณ: a–z, 0–9, จุด หรือขีดล่าง",
    "At least 8 characters with a letter and a number": "อย่างน้อย 8 ตัว มีทั้งตัวอักษรและตัวเลข",
    "At least 8 characters with a letter and a number.": "อย่างน้อย 8 ตัว มีทั้งตัวอักษรและตัวเลข",
    "Confirm password": "ยืนยันรหัสผ่าน", "Already have an account?": "มีบัญชีอยู่แล้ว?", "Don't have an account?": "ยังไม่มีบัญชี?",
    "Create account": "สร้างบัญชี", "Forgot your password? Ask an admin to reset it.": "ลืมรหัสผ่าน? ให้แอดมินช่วยรีเซ็ต",
    # ---- errors
    "Error 404": "ข้อผิดพลาด 404", "Page not found": "ไม่พบหน้านี้", "Back to the feed": "กลับไปหน้าค้นหาลุค",
    "The look may have been removed by its poster or an admin.": "ลุคนี้อาจถูกลบโดยคนโพสต์หรือแอดมิน",
    "Not allowed": "ไม่มีสิทธิ์", "Something went wrong": "มีบางอย่างผิดพลาด", "Too many requests": "ส่งคำขอถี่เกินไป",
    # ---- my page / posts / profile / security
    "Account": "บัญชี", "Live": "เผยแพร่อยู่", "Drafts": "ดราฟต์", "Draft": "ดราฟต์", "Hidden by admin": "ถูกแอดมินซ่อน",
    "Delete": "ลบ", "Filter posts": "กรองโพสต์", "Nothing here": "ยังไม่มีอะไร", "No posts yet": "ยังไม่มีโพสต์",
    "Share an outfit with its shop links.": "แชร์ชุดพร้อมลิงก์ร้าน", "My posts · edit or delete": "โพสต์ของฉัน · แก้ไขหรือลบ",
    "Posts": "โพสต์", "Saves": "การบันทึก", "Link clicks": "คลิกลิงก์", "Earnings this month": "รายได้เดือนนี้",
    "Simulated": "จำลอง", "Earnings, last 30 days": "รายได้ 30 วันล่าสุด", "Today": "วันนี้", "Clicks by shop": "คลิกแยกตามร้าน",
    "Clicks": "คลิก", "Earnings": "รายได้", "Status": "สถานะ", "Actions": "จัดการ",
    "You get 70% of the shop commission when someone buys through your links. These numbers are simulated: 5% of clicks are counted as purchases at a 5% commission.":
        "คุณได้ 70% ของค่าคอมจากร้าน เมื่อมีคนซื้อผ่านลิงก์ของคุณ ตัวเลขนี้เป็นการจำลอง: นับว่า 5% ของคลิกเกิดการซื้อ ที่ค่าคอม 5%",
    "Your @handle on every look.": "@ของคุณที่แสดงบนทุกลุค", "Bio": "แนะนำตัว",
    "Payout account (for commission)": "บัญชีรับเงิน (สำหรับค่าคอม)",
    "Only used if real payouts start. In this project earnings are simulated.": "ใช้เมื่อเริ่มจ่ายเงินจริงเท่านั้น ตอนนี้รายได้ยังเป็นแบบจำลอง",
    "Save profile": "บันทึกโปรไฟล์", "PromptPay name or ID": "ชื่อหรือเบอร์ PromptPay",
    "e.g. Minimal · formal looks under ฿1,000": "เช่น มินิมอล · ลุคทางการไม่เกิน ฿1,000",
    "Google account": "บัญชี Google", "Not linked": "ยังไม่ได้เชื่อม", "Linked": "เชื่อมแล้ว",
    "Google sign-in isn't set up on this server yet.": "เซิร์ฟเวอร์นี้ยังไม่ได้ตั้งค่า Google sign-in",
    "Change password": "เปลี่ยนรหัสผ่าน", "Current password": "รหัสผ่านปัจจุบัน", "New password": "รหัสผ่านใหม่",
    "Confirm new password": "ยืนยันรหัสผ่านใหม่", "Save password": "บันทึกรหัสผ่าน", "Where you're logged in": "อุปกรณ์ที่เข้าสู่ระบบอยู่",
    "Sessions are kept on our server. Each one ends after 30 minutes without activity, and you'll be asked to log in again.":
        "เซสชันเก็บไว้บนเซิร์ฟเวอร์ของเรา ถ้าไม่ได้ใช้งาน 30 นาที ระบบจะให้เข้าสู่ระบบใหม่",
    "Device": "อุปกรณ์", "Started (UTC)": "เริ่ม (UTC)", "Last active": "ใช้งานล่าสุด", "Expires": "หมดอายุ",
    "This device": "อุปกรณ์นี้", "just now": "เมื่อสักครู่", "Log out other devices": "ออกจากระบบอุปกรณ์อื่น",
    "Set a password": "ตั้งรหัสผ่าน",
    # ---- post form
    "New look": "ลุคใหม่", "Edit look": "แก้ไขลุค", "Add full-body photos": "เพิ่มรูปเต็มตัว",
    "1 photo is enough · up to 3 · JPG, PNG or WebP": "รูปเดียวก็พอ · สูงสุด 3 รูป · JPG, PNG หรือ WebP",
    "Photo tips": "ทริกถ่ายรูป", "Full body, head to shoes": "เต็มตัว ตั้งแต่หัวจรดรองเท้า",
    "Natural light, no heavy filters": "แสงธรรมชาติ ไม่ใส่ฟิลเตอร์หนัก", "Up to 3 photos": "สูงสุด 3 รูป",
    "We remove location data from your photo when you upload it.": "เราลบข้อมูลตำแหน่งออกจากรูปให้ตอนอัปโหลด",
    "Details": "รายละเอียด", "Title": "ชื่อลุค", "Keep it short.": "สั้นๆ พอ", "Sizes this look comes in": "ไซส์ที่ลุคนี้มี",
    "Every piece needs a shop link from Shopee, TikTok Shop or Lazada. For Lazada links we fill in the price for you; change it if it's different.":
        "ทุกชิ้นต้องมีลิงก์จาก Shopee, TikTok Shop หรือ Lazada ถ้าเป็นลิงก์ Lazada เราจะใส่ราคาให้เอง แก้ได้ถ้าไม่ตรง",
    "Remove": "เอาออก", "Shop link": "ลิงก์ร้าน", "Name": "ชื่อสินค้า", "Price (฿)": "ราคา (฿)", "Size": "ไซส์",
    "Fit note (optional)": "หมายเหตุเรื่องไซส์ (ไม่บังคับ)", "Add another piece": "เพิ่มชิ้น", "Total, calculated for you": "ราคารวม คิดให้อัตโนมัติ",
    "I confirm the photo is mine and every link goes to the real item.": "ยืนยันว่ารูปเป็นของฉัน และทุกลิงก์ไปที่สินค้าจริง",
    "Save draft": "บันทึกดราฟต์", "Post look": "โพสต์ลุค", "Piece": "ชิ้น", "Delete look": "ลบลุค", "Save changes": "บันทึกการแก้ไข",
    "Paste the product link from the shop": "วางลิงก์สินค้าจากร้าน", "e.g. Soft beige wedding guest": "เช่น ชุดไปงานแต่งโทนเบจ",
    "e.g. Satin slip dress, beige": "เช่น เดรสสายเดี่ยวผ้าซาติน สีเบจ", "e.g. fits true to size": "เช่น ไซส์ตรง",
    "e.g. Pearl hair clip set": "เช่น กิ๊บมุก", "Keep": "เก็บ",
    "Some details need fixing before this look can go live. They're marked below.": "ยังมีบางช่องต้องแก้ก่อนโพสต์ได้ ดูที่ช่องที่ขึ้นสีแดง",
    "Add at least one full-body photo.": "เพิ่มรูปเต็มตัวอย่างน้อย 1 รูป", "Give the look a short name.": "ตั้งชื่อลุคสั้นๆ",
    "Looks for": "ลุคสำหรับ", "Women": "ผู้หญิง", "Men": "ผู้ชาย", "Anyone": "ใส่ได้ทุกเพศ", "Pick who this look is for.": "เลือกว่าลุคนี้สำหรับใคร",
    "Size worn in the photo": "ไซส์ที่ใส่ในรูป",
    "Pick an occasion.": "เลือกโอกาส", "Pick a style.": "เลือกสไตล์", "Pick one or two styles.": "เลือกสไตล์ 1–2 แบบ", "Pick up to 2.": "เลือกได้ไม่เกิน 2 แบบ", "Pick the sizes this look comes in.": "เลือกไซส์ที่ลุคนี้มี",
    "Add at least one piece with its shop link.": "เพิ่มอย่างน้อย 1 ชิ้นพร้อมลิงก์ร้าน", "Name this piece.": "ใส่ชื่อชิ้นนี้",
    "This link doesn't open a shop item (Shopee, TikTok Shop or Lazada).": "ลิงก์นี้ไม่ใช่สินค้าจาก Shopee, TikTok Shop หรือ Lazada",
    "Pick at least one occasion.": "เลือกโอกาสอย่างน้อย 1 อย่าง", "Pick one or more.": "เลือกได้มากกว่า 1 อย่าง", "Every occasion": "ทุกโอกาส",
    "Price must be a number in baht, 1 to 100,000.": "ราคาต้องเป็นตัวเลข 1 ถึง 100,000 บาท",
    "Please confirm the photo is yours and the links are real.": "กรุณายืนยันว่ารูปเป็นของคุณ และลิงก์เป็นของจริง",
    "We couldn't open this short link. Open the item in the shop and copy its full address instead.":
        "เปิดลิงก์สั้นนี้ไม่ได้ ลองเปิดสินค้าในร้านแล้วคัดลอกลิงก์เต็มแทน",
    "This link is too long. Open the item in the shop and copy its address again.": "ลิงก์ยาวเกินไป ลองคัดลอกลิงก์สินค้าใหม่อีกครั้ง",
    # ---- notifications
    "Notifications": "การแจ้งเตือน", "Reason": "เหตุผล", "Fix the link": "แก้ลิงก์", "Open": "เปิด",
    "No notifications": "ยังไม่มีการแจ้งเตือน", "When an admin checks your links or posts, you'll see it here.": "เมื่อแอดมินตรวจลิงก์หรือโพสต์ของคุณ จะแจ้งตรงนี้",
    "Rejected by admin:": "แอดมินไม่อนุมัติ:", "Paste a new link to send it for checking again.": "วางลิงก์ใหม่เพื่อส่งให้ตรวจอีกครั้ง",
    "Link blocked": "ลิงก์ถูกปิด",
    # ---- admin
    "· Admin": "· แอดมิน", "Platform": "ร้าน", "Overview": "ภาพรวม", "Posts & links": "โพสต์และลิงก์", "Affiliate links": "ลิงก์ Affiliate",
    "Database": "ฐานข้อมูล", "Users": "ผู้ใช้", "Reported posts": "โพสต์ที่ถูกรายงาน", "Earnings & log": "รายได้และประวัติ",
    "Last 30 days": "30 วันล่าสุด", "This year": "ปีนี้", "Last 7 days": "7 วันล่าสุด", "Total earnings": "รายได้รวม",
    "Shop link clicks": "คลิกลิงก์ร้าน", "Live posts": "โพสต์ที่เผยแพร่", "Open reports": "รายงานที่รอจัดการ", "See all": "ดูทั้งหมด",
    "Top reason": "เหตุผลหลัก", "Reports": "รายงาน", "Links": "ลิงก์", "Action": "จัดการ", "Review": "ดูโพสต์", "Hide": "ซ่อน",
    "Restore": "คืนค่า", "Verify": "อนุมัติ", "Reject": "ไม่อนุมัติ", "Link": "ลิงก์",
    "Reason (optional, sent to the poster)": "เหตุผล (ไม่บังคับ ส่งถึงคนโพสต์)", "Reason (sent to the poster)": "เหตุผล (ส่งถึงคนโพสต์)",
    "Hide and tell the poster": "ซ่อนและแจ้งคนโพสต์", "Remove and tell the poster": "ลบและแจ้งคนโพสต์",
    "Reject and tell the poster": "ไม่อนุมัติและแจ้งคนโพสต์", "e.g. The link opens a different item from the photo": "เช่น ลิงก์เปิดไปสินค้าคนละชิ้นกับในรูป",
    "Earnings by week": "รายได้รายสัปดาห์", "Simulated earnings for the last five weeks": "รายได้จำลอง 5 สัปดาห์ล่าสุด",
    "Switch to English": "Switch to English", "No open reports.": "ไม่มีรายงานที่รอจัดการ", "Every link has been checked.": "ตรวจลิงก์ครบแล้ว",
    "Open each link, check it goes to the real item at the shown price, then verify it. Rejected links are blocked for everyone.":
        "เปิดทีละลิงก์ เช็กว่าไปที่สินค้าจริงและราคาตรง แล้วกดอนุมัติ ถ้าไม่อนุมัติ ปุ่มซื้อของชิ้นนั้นจะถูกปิดไว้จนกว่าคนโพสต์จะแก้",
    "Hidden": "ซ่อนอยู่", "hidden": "ซ่อนอยู่", "removed": "ลบแล้ว", "draft": "ดราฟต์", "Removed": "ลบแล้ว", "Total": "รวม", "No hidden posts.": "ไม่มีโพสต์ที่ซ่อนอยู่",
    "No removed posts.": "ไม่มีโพสต์ที่ถูกลบ", "No draft posts.": "ไม่มีดราฟต์", "No live posts.": "ไม่มีโพสต์ที่เผยแพร่",
    "Search users": "ค้นหาผู้ใช้", "User": "ผู้ใช้", "Role": "บทบาท", "Sign-in": "วิธีเข้าสู่ระบบ", "Member": "สมาชิก",
    "Active": "ใช้งานได้", "Suspended": "ถูกระงับ", "Make admin": "ตั้งเป็นแอดมิน", "Make member": "ตั้งเป็นสมาชิก",
    "Suspend": "ระงับบัญชี", "Unsuspend": "ยกเลิกการระงับ", "You": "คุณ", "Search email or @username": "ค้นหาอีเมลหรือ @ชื่อผู้ใช้",
    "No real money moves in this project. Earnings = shop-link clicks × 5% assumed purchase rate × 5% commission. Posters get 70%, the site keeps 30%.":
        "โปรเจกต์นี้ยังไม่มีเงินจริง รายได้ = คลิกลิงก์ร้าน × อัตราซื้อสมมติ 5% × ค่าคอม 5% คนโพสต์ได้ 70% เว็บเก็บ 30%",
    "Poster": "คนโพสต์", "Site": "เว็บ", "Admin actions": "สิ่งที่แอดมินทำ", "When (UTC)": "เวลา (UTC)", "Target": "เป้าหมาย",
    "No admin actions yet.": "ยังไม่มีประวัติการทำงานของแอดมิน",
    "Shop buttons use the site's own affiliate link when there is one. Posters only paste normal product links. Clicks are counted either way.":
        "ปุ่มซื้อจะใช้ลิงก์ affiliate ของเว็บถ้ามี คนโพสต์แค่วางลิงก์สินค้าปกติ และนับคลิกทุกครั้งไม่ว่าจะเป็นลิงก์แบบไหน",
    "links converted": "ลิงก์ที่แปลงแล้ว", "Lazada · automatic": "Lazada · แปลงอัตโนมัติ", "API not set up": "ยังไม่ได้ตั้งค่า API",
    "API connected": "เชื่อมต่อ API แล้ว", "Add": "ใส่",
    "to the server's environment and restart. New Lazada links are then converted as soon as someone posts.":
        "ในเซิร์ฟเวอร์แล้วรีสตาร์ท จากนั้นลิงก์ Lazada จะถูกแปลงทันทีที่มีคนโพสต์",
    "Convert all waiting Lazada links": "แปลงลิงก์ Lazada ที่รออยู่ทั้งหมด", "Update Lazada prices now": "อัปเดตราคา Lazada ตอนนี้",
    "Prices also update by themselves every 6 hours.": "ราคาจะอัปเดตเองทุก 6 ชั่วโมงด้วย", "Waiting": "รอแปลง", "Converted": "แปลงแล้ว",
    "Failed": "ไม่สำเร็จ", "Convert": "แปลง", "Redo": "แปลงใหม่", "No Lazada pieces yet.": "ยังไม่มีชิ้นจาก Lazada",
    "Open Shopee Custom Link": "เปิด Shopee Custom Link", "For one look below, click": "เลือกลุคด้านล่าง แล้วกด",
    "Copy all links": "คัดลอกลิงก์ทั้งหมด", "and paste them into Custom Link (one per line).": "แล้ววางใน Custom Link (บรรทัดละลิงก์)",
    "Copy": "คัดลอก", "and": "และ", "into the matching boxes in Shopee, then click รับลิงก์ (Get link).": "ลงช่องเดียวกันใน Shopee แล้วกด รับลิงก์",
    "Shopee lists the links in the same order. Paste each one into the box next to its piece.": "Shopee จะเรียงลิงก์ตามลำดับเดิม วางแต่ละลิงก์ในช่องข้างชิ้นนั้น",
    "Click": "กด", "Save this batch": "บันทึกชุดนี้", "Copy link": "คัดลอกลิงก์", "Converted recently": "แปลงล่าสุด",
    "Every Shopee link has an affiliate link.": "ทุกลิงก์ Shopee มีลิงก์ affiliate แล้ว",
    "Paste the s.shopee.co.th/… link from Custom Link": "วางลิงก์ s.shopee.co.th/… จาก Custom Link",
    "Connected to": "เชื่อมต่อกับ", "· read-only view · passwords, secrets and session data are hidden": "· ดูได้อย่างเดียว · รหัสผ่าน ความลับ และข้อมูลเซสชันถูกซ่อน",
    "Pick a table above to see its rows. Newest rows come first.": "เลือกตารางด้านบนเพื่อดูข้อมูล แถวใหม่สุดอยู่บนสุด",
    "This table is empty.": "ตารางนี้ยังว่าง", "•••• hidden": "•••• ซ่อนไว้", "← Newer": "← ใหม่กว่า", "Older →": "เก่ากว่า →",
    "Write a reason so the poster knows what to fix.": "ใส่เหตุผลด้วย คนโพสต์จะได้รู้ว่าต้องแก้อะไร",
    "Reports dismissed. The look stays live.": "ปิดรายงานแล้ว ลุคยังเผยแพร่อยู่",
    "You can't change your own role or status here.": "เปลี่ยนบทบาทหรือสถานะของตัวเองตรงนี้ไม่ได้",
    "Paste at least one affiliate link first.": "วางลิงก์ affiliate อย่างน้อย 1 ลิงก์ก่อน",
    "Affiliate link removed. The Shop button uses the normal link again.": "เอาลิงก์ affiliate ออกแล้ว ปุ่มซื้อกลับไปใช้ลิงก์ปกติ",
    "Lazada API isn't set up.": "ยังไม่ได้ตั้งค่า Lazada API",
    "Lazada API isn't set up: add LAZADA_APP_KEY, LAZADA_APP_SECRET and LAZADA_USER_TOKEN, then restart.":
        "ยังไม่ได้ตั้งค่า Lazada API: ใส่ LAZADA_APP_KEY, LAZADA_APP_SECRET และ LAZADA_USER_TOKEN แล้วรีสตาร์ท",
    "Link marked verified.": "อนุมัติลิงก์แล้ว", "Link marked rejected. The poster was told why.": "ไม่อนุมัติลิงก์แล้ว แจ้งเหตุผลให้คนโพสต์แล้ว",
    "Link marked broken.": "ทำเครื่องหมายว่าลิงก์เสียแล้ว", "Link marked unchecked.": "รีเซ็ตเป็นยังไม่ได้ตรวจแล้ว",
    # ---- approvals
    "Waiting for approval": "รออนุมัติ", "Not approved": "ไม่ผ่านการอนุมัติ", "Approved": "อนุมัติแล้ว", "Approve": "อนุมัติ",
    "Don't approve": "ไม่อนุมัติ", "Don't approve and tell the poster": "ไม่อนุมัติและแจ้งคนโพสต์", "Approval": "การอนุมัติ",
    "Posts": "โพสต์", "Platform": "ร้าน", "Affiliate": "Affiliate", "Didn't convert": "แปลงไม่สำเร็จ",
    "Convert on Affiliate links": "ไปแปลงที่หน้าลิงก์ Affiliate", "No affiliate program": "ไม่มีระบบ affiliate",
    "Note": "หมายเหตุ", "Note:": "หมายเหตุ:", "Our link": "ลิงก์ของเรา",
    "No commission: Lazada gives no affiliate link for this product (the shop isn't in Lazada's affiliate program). This piece earns nothing.":
        "ไม่มีค่าคอม: Lazada ไม่ให้ลิงก์ affiliate ของสินค้านี้ (ร้านไม่ได้ร่วมโปรแกรม affiliate ของ Lazada) ชิ้นนี้จะไม่ได้รายได้",
    "No commission: we have no affiliate program with this shop. This piece earns nothing.":
        "ไม่มีค่าคอม: ร้านนี้ไม่มีโปรแกรม affiliate กับเรา ชิ้นนี้จะไม่ได้รายได้",
    "Lazada didn't answer. It will be tried again; you can approve now.": "Lazada ไม่ตอบกลับ ระบบจะลองใหม่อีกครั้ง อนุมัติไปก่อนได้",
    "Convert it on Affiliate links to earn commission.": "ไปแปลงที่หน้าลิงก์ Affiliate ถึงจะได้ค่าคอม",
    "Nothing waiting": "ไม่มีโพสต์ที่รออยู่", "Every post is approved.": "ทุกโพสต์อนุมัติแล้ว", "Nothing waiting.": "ไม่มีโพสต์ที่รออยู่",
    "Posts with links we can't turn into our affiliate link automatically (Shopee, TikTok Shop, or a Lazada link that didn't convert) wait here. Posts where every link converted by itself go live straight away. Problems with live posts come in through":
        "โพสต์ที่มีลิงก์ซึ่งแปลงเป็นลิงก์ affiliate ของเว็บอัตโนมัติไม่ได้ (Shopee, TikTok Shop หรือลิงก์ Lazada ที่แปลงไม่สำเร็จ) จะรออยู่ที่นี่ ส่วนโพสต์ที่ทุกลิงก์แปลงได้เองจะขึ้นทันที ปัญหาของโพสต์ที่ขึ้นแล้วจะมาทาง",
    "Waiting for an admin to approve this look. Only you and the admins can see it until then.":
        "ลุคนี้รอแอดมินอนุมัติอยู่ ตอนนี้มีแค่คุณกับแอดมินที่เห็น",
    "Not approved yet.": "ยังไม่ผ่านการอนุมัติ", "Not approved yet:": "ยังไม่ผ่านการอนุมัติ:", "Edit the look": "แก้ไขลุค",
    "and post it again.": "แล้วโพสต์ใหม่อีกครั้ง", "Fix it below and post again.": "แก้ด้านล่างแล้วโพสต์ใหม่", "Admin:": "แอดมิน:",
    "Thanks! An admin will check this look's links before it shows on Discover. We'll tell you under the bell.":
        "ขอบคุณ! แอดมินจะเช็กลิงก์ของลุคนี้ก่อนขึ้นหน้าค้นหาลุค ผลจะแจ้งที่กระดิ่ง",
    "Your look is live.": "ลุคของคุณขึ้นแล้ว!",
    # ---- flash messages
    "Your session expired. Please log in again.": "เซสชันหมดอายุ เข้าสู่ระบบใหม่อีกครั้งนะ",
    "Too many wrong passwords. Try again in a few minutes.": "ใส่รหัสผิดหลายครั้งเกินไป รอสักครู่แล้วลองใหม่",
    "That email and password don't match.": "อีเมลกับรหัสผ่านไม่ตรงกัน",
    "This account has been suspended. Contact the admin team.": "บัญชีนี้ถูกระงับ ติดต่อทีมแอดมิน",
    "Account created. You can now save, post and swipe.": "สร้างบัญชีแล้ว บันทึก โพสต์ และปัดเลือกลุคได้เลย",
    "Google sign-in was cancelled.": "ยกเลิกการเข้าสู่ระบบด้วย Google แล้ว",
    "Google sign-in was cancelled or failed. Try again.": "เข้าสู่ระบบด้วย Google ไม่สำเร็จ ลองใหม่อีกครั้ง",
    "Your Google email isn't verified, so we can't use it.": "อีเมล Google ของคุณยังไม่ได้ยืนยัน เลยใช้ไม่ได้",
    "Account created with Google.": "สร้างบัญชีด้วย Google แล้ว", "You're logged out.": "ออกจากระบบแล้ว",
    "Tick the box to say you agree, or go back to browsing.": "ติ๊กช่องเพื่อยอมรับก่อน หรือกลับไปดูลุคต่อ",
    "Thanks! You can post looks now.": "ขอบคุณ! โพสต์ลุคได้เลย", "Draft saved. Only you can see it.": "บันทึกดราฟต์แล้ว มีแค่คุณที่เห็น",
    "Your look is live. Links show “Not checked yet” until an admin verifies them.": "โพสต์ลุคแล้ว! ลิงก์จะขึ้นว่า “ยังไม่ได้ตรวจ” จนกว่าแอดมินจะตรวจ",
    "Look updated.": "แก้ไขลุคแล้ว", "Look deleted.": "ลบลุคแล้ว", "Profile saved.": "บันทึกโปรไฟล์แล้ว",
    "Your current password is wrong.": "รหัสผ่านปัจจุบันไม่ถูก", "The two new passwords don't match.": "รหัสผ่านใหม่สองช่องไม่ตรงกัน",
    "Password changed. Other devices were logged out.": "เปลี่ยนรหัสผ่านแล้ว อุปกรณ์อื่นถูกออกจากระบบ",
    "Logged out of every other device.": "ออกจากระบบอุปกรณ์อื่นทั้งหมดแล้ว", "Log in to save this look.": "เข้าสู่ระบบเพื่อบันทึกลุคนี้",
    "Pick a reason for the report.": "เลือกเหตุผลที่รายงาน", "Thanks. Your report went to the admin team.": "ขอบคุณ ส่งรายงานถึงทีมแอดมินแล้ว",
    "Pick at least 2 looks to compare.": "เลือกอย่างน้อย 2 ลุคเพื่อเทียบ", "Log in to continue.": "เข้าสู่ระบบก่อนนะ",
    "Enter a real email address.": "ใส่อีเมลจริง", "Tell people what to call you.": "ใส่ชื่อที่อยากให้คนอื่นเรียก",
    "3–20 characters: a–z, 0–9, dot or underscore.": "3–20 ตัว: a–z, 0–9, จุด หรือขีดล่าง",
    "The two passwords don't match.": "รหัสผ่านสองช่องไม่ตรงกัน", "That email is already registered.": "อีเมลนี้สมัครไว้แล้ว",
    "That username is taken.": "ชื่อผู้ใช้นี้มีคนใช้แล้ว",
}

# (regex, function(match, tr) -> Thai). Checked in order when there's no exact match.
PATTERNS = [
    (r"^Commission (\S+)$", lambda m, tr: f"ค่าคอม {m[1]}"),
    (r"^(\d+) of (\d+) pieces? earns? no commission\. You can still approve; their Shop buttons use the normal link\.$",
     lambda m, tr: f"มี {m[1]} จาก {m[2]} ชิ้นที่ไม่ได้ค่าคอม ยังอนุมัติได้ แต่ปุ่มร้านของชิ้นนั้นจะใช้ลิงก์ธรรมดา"),
    (r"^(฿[\d,]+) left for snacks$", lambda m, tr: f"เหลือค่าขนมอีก {m[1]}"),
    (r"^(฿[\d,]+) over budget$", lambda m, tr: f"เกินงบไป {m[1]}"),
    (r"^Your look “(.+)” was approved and is now on Discover\.$", lambda m, tr: f"ลุค “{m[1]}” อนุมัติแล้ว ขึ้นหน้าค้นหาลุคแล้ว"),
    (r"^Your look “(.+)” wasn't approved yet\.$", lambda m, tr: f"ลุค “{m[1]}” ยังไม่ผ่านการอนุมัติ"),
    (r"^“(.+)” is approved and live\.$", lambda m, tr: f"อนุมัติ “{m[1]}” แล้ว ขึ้นเว็บแล้ว"),
    (r"^“(.+)” was sent back to the poster with your reason\.$", lambda m, tr: f"ส่ง “{m[1]}” กลับไปให้คนโพสต์พร้อมเหตุผลแล้ว"),
    (r"^Waiting for approval (\d+)$", lambda m, tr: f"รออนุมัติ {m[1]}"),
    (r"^Waiting for approval · (\d+)$", lambda m, tr: f"รออนุมัติ · {m[1]}"),
    (r"^(\d+) Shopee links? still need converting\..*$", lambda m, tr: f"ยังมีลิงก์ Shopee {m[1]} ลิงก์ที่ยังไม่ได้แปลง อนุมัติก่อนแล้วค่อยแปลงทีหลังได้ แต่ปุ่มซื้อของชิ้นนั้นจะใช้ลิงก์ปกติไปก่อน"),
    (r"^Links open in (.+)\. We may earn a commission when you buy, at no extra cost to you\. Something wrong with a link\? Tap Report\.$",
     lambda m, tr: f"ลิงก์จะเปิดใน {m[1].replace(' and ', ' และ ')} เว็บอาจได้ค่าคอมเมื่อคุณซื้อ โดยคุณไม่ต้องจ่ายเพิ่ม ถ้าลิงก์มีปัญหา กดรายงานได้เลย"),
    (r"^@(\S+) · (.+) · (฿[\d,]+) · (\d+) (minute|hour|day|week|month|year)s? ago$",
     lambda m, tr: f"@{m[1]} · {tr(m[2])} · {m[3]} · {m[4]} {dict(minute='นาที', hour='ชั่วโมง', day='วัน', week='สัปดาห์', month='เดือน', year='ปี')[m[5]]}ที่แล้ว"),
    (r"^@(\S+) · (.+) · (฿[\d,]+) · just now$", lambda m, tr: f"@{m[1]} · {tr(m[2])} · {m[3]} · เมื่อสักครู่"),
    (r"^@(\S+) · (\d+) pieces?(.*)$", lambda m, tr: f"@{m[1]} · {m[2]} ชิ้น" + (f" · {tr(m[3].strip(' ·'))}" if m[3].strip(" ·") else "")),
    (r"^in (.+) · (฿[\d,]+)$", lambda m, tr: f"ในลุค {m[1]} · {m[2]}"),
    (r"^Site (\d+)% · posters (\d+)%$", lambda m, tr: f"เว็บ {m[1]}% · คนโพสต์ {m[2]}%"),
    (r"^(\d+) new this week$", lambda m, tr: f"ใหม่ {m[1]} สัปดาห์นี้"),
    (r"^Oldest (\d+) (minute|hour|day|week|month)s? ago$",
     lambda m, tr: f"เก่าสุด {m[1]} {dict(minute='นาที', hour='ชั่วโมง', day='วัน', week='สัปดาห์', month='เดือน')[m[2]]}ที่แล้ว"),
    (r"^(\d+) broken$", lambda m, tr: f"เสีย {m[1]}"),
    (r"^(\d+) unverified$", lambda m, tr: f"ยังไม่ตรวจ {m[1]}"),
    (r"^(\d+) verified$", lambda m, tr: f"ตรวจแล้ว {m[1]}"),
    (r"^(\d+) of (\d+) verified$", lambda m, tr: f"ตรวจแล้ว {m[1]} จาก {m[2]}"),
    (r"^Links waiting for verification · (\d+)$", lambda m, tr: f"ลิงก์ที่รอตรวจ · {m[1]}"),
    (r"^Shopee · by hand · (\d+) waiting$", lambda m, tr: f"Shopee · แปลงเอง · รอ {m[1]}"),
    (r"^· (\d+) pieces?$", lambda m, tr: f"· {m[1]} ชิ้น"),
    (r"^(\d+) rows?$", lambda m, tr: f"{m[1]} แถว"),
    (r"^(\d+) pieces?$", lambda m, tr: f"{m[1]} ชิ้น"),
    (r"^“(.+)” is hidden from the feed\.$", lambda m, tr: f"ซ่อน “{m[1]}” จากหน้าค้นหาลุคแล้ว"),
    (r"^“(.+)” was removed\.$", lambda m, tr: f"ลบ “{m[1]}” แล้ว"),
    (r"^“(.+)” is live again\.$", lambda m, tr: f"“{m[1]}” กลับมาเผยแพร่แล้ว"),
    (r"^@(\S+) is now an admin\.$", lambda m, tr: f"@{m[1]} เป็นแอดมินแล้ว"),
    (r"^@(\S+) is now a member\.$", lambda m, tr: f"@{m[1]} เป็นสมาชิกแล้ว"),
    (r"^@(\S+) is suspended and logged out\. Their looks are hidden\.$", lambda m, tr: f"ระงับ @{m[1]} และออกจากระบบแล้ว ลุคของเขาถูกซ่อน"),
    (r"^@(\S+) can log in again\. Restore their looks from Posts & links if needed\.$",
     lambda m, tr: f"@{m[1]} เข้าสู่ระบบได้อีกครั้ง คืนค่าลุคได้ที่ โพสต์และลิงก์"),
    (r"^Saved (\d+) Shopee affiliate links?\. Shop buttons now use them\.$", lambda m, tr: f"บันทึกลิงก์ affiliate Shopee {m[1]} ลิงก์แล้ว ปุ่มซื้อใช้ลิงก์นี้แล้ว"),
    (r"^(\d+) links? weren't Shopee links .*$", lambda m, tr: f"มี {m[1]} ลิงก์ที่ไม่ใช่ลิงก์ Shopee (ต้องขึ้นต้นด้วย https://s.shopee.co.th/ หรือ https://shopee.co.th/) เลยไม่ได้บันทึก"),
    (r"^Lazada prices checked: (\d+), changed: (\d+)\.$", lambda m, tr: f"เช็กราคา Lazada {m[1]} ชิ้น เปลี่ยน {m[2]} ชิ้น"),
    (r"^Lazada: converted (\d+), failed (\d+)\.(.*)$", lambda m, tr: f"Lazada: แปลงสำเร็จ {m[1]} ไม่สำเร็จ {m[2]}" + (" ดูเหตุผลข้างแต่ละลิงก์" if m[3] else "")),
    (r"^Lazada said: (.+)$", lambda m, tr: f"Lazada ตอบว่า: {m[1]}"),
    (r"^Sub_id (\d): (.+)$", lambda m, tr: f"Sub_id {m[1]}: {m[2]}"),
    (r"^An admin rejected the link for “(.+)” in your look “(.+)”\.$", lambda m, tr: f"แอดมินไม่อนุมัติลิงก์ของ “{m[1]}” ในลุค “{m[2]}”"),
    (r"^An admin hid your look “(.+)”\.$", lambda m, tr: f"แอดมินซ่อนลุค “{m[1]}” ของคุณ"),
    (r"^An admin removed your look “(.+)”\.$", lambda m, tr: f"แอดมินลบลุค “{m[1]}” ของคุณ"),
    (r"^(\d+) links? rejected$", lambda m, tr: f"ลิงก์ไม่ผ่าน {m[1]}"),
    (r"^Notifications: (\d+) new$", lambda m, tr: f"การแจ้งเตือน: ใหม่ {m[1]}"),
    (r"^(.+) · Taenglook$", lambda m, tr: f"{tr(m[1])} · Taenglook"),
    (r"^(\d+) looks?$", lambda m, tr: f"{m[1]} ลุค"),
    (r"^Show (\d+) looks?$", lambda m, tr: f"แสดง {m[1]} ลุค"),
    (r"^total · (\d+) pcs$", lambda m, tr: f"รวม · {m[1]} ชิ้น"),
    (r"^Total · (\d+) pieces?$", lambda m, tr: f"รวม · {m[1]} ชิ้น"),
    (r"^(฿[\d,]+) · (\d+) pcs$", lambda m, tr: f"{m[1]} · {m[2]} ชิ้น"),
    (r"^More (.+) looks$", lambda m, tr: f"ลุค{tr(m[1], cap=True)}อื่นๆ"),
    (r"^(.+) looks$", lambda m, tr: f"ลุค{tr(m[1])}" if tr(m[1]) != m[1] else None),
    (r"^Save look: (.+)$", lambda m, tr: f"บันทึกลุค: {m[1]}"),
    (r"^Remove from saved: (.+)$", lambda m, tr: f"เอาออกจากที่บันทึก: {m[1]}"),
    (r"^Full-body photo of (.+), (\d+) of (\d+)$", lambda m, tr: f"รูปเต็มตัวของ {m[1]} รูปที่ {m[2]} จาก {m[3]}"),
    (r"^Full-body photo of (.+)$", lambda m, tr: f"รูปเต็มตัวของ {m[1]}"),
    (r"^Full-body photo · (\d+)/(\d+)$", lambda m, tr: f"รูปเต็มตัว · {m[1]}/{m[2]}"),
    (r"^Photo of (.+)$", lambda m, tr: f"รูปของ {m[1]}"),
    (r"^Current photo (\d+)$", lambda m, tr: f"รูปปัจจุบัน {m[1]}"),
    (r"^Show photo (\d+)$", lambda m, tr: f"ดูรูปที่ {m[1]}"),
    (r"^Select (.+)$", lambda m, tr: f"เลือก {m[1]}"),
    (r"^Keep or drop (.+)$", lambda m, tr: f"เก็บหรือตัด {m[1]}"),
    (r"^Delete “(.+)”\? This can't be undone\.$", lambda m, tr: f"ลบ “{m[1]}” ใช่ไหม? ย้อนกลับไม่ได้นะ"),
    (r"^Remove “(.+)” for everyone\?$", lambda m, tr: f"ลบ “{m[1]}” สำหรับทุกคนใช่ไหม?"),
    (r"^Shop (.+) on (.+) \(opens in a new tab\)$", lambda m, tr: f"ซื้อ {m[1]} ที่ {m[2]} (เปิดแท็บใหม่)"),
    (r"^Remove filter (.+)$", lambda m, tr: f"เอาตัวกรอง {tr(m[1])} ออก"),
    (r"^Piece (\d+)$", lambda m, tr: f"ชิ้นที่ {m[1]}"),
    (r"^Keeping (\d+) · dropping (\d+)$", lambda m, tr: f"เก็บ {m[1]} · ตัดออก {m[2]}"),
    (r"^(\d+) of (\d+)$", lambda m, tr: f"{m[1]} จาก {m[2]}"),
    (r"^of (\d+)$", lambda m, tr: f"จาก {m[1]}"),
    (r"^· (\d+) (minute|hour|day|week|month|year)s? ago$",
     lambda m, tr: f"· {m[1]} {dict(minute='นาที', hour='ชั่วโมง', day='วัน', week='สัปดาห์', month='เดือน', year='ปี')[m[2]]}ที่แล้ว"),
    (r"^(\d+) (minute|hour|day|week|month|year)s? ago$",
     lambda m, tr: f"{m[1]} {dict(minute='นาที', hour='ชั่วโมง', day='วัน', week='สัปดาห์', month='เดือน', year='ปี')[m[2]]}ที่แล้ว"),
    (r"^Welcome back, (.+)\.$", lambda m, tr: f"ยินดีต้อนรับกลับมา {m[1]}"),
    (r"^Saved (\d+) looks?\.$", lambda m, tr: f"บันทึก {m[1]} ลุคแล้ว"),
    (r"^(.+) · (\d+) (picked|liked) · tap a photo to open the post with all its shop links$",
     lambda m, tr: f"{tr(m[1])} · {'เลือก' if m[3] == 'picked' else 'ชอบ'} {m[2]} ลุค · แตะรูปเพื่อเปิดโพสต์พร้อมลิงก์ร้านทั้งหมด"),
    (r"^(.+) · (\d+) pieces? · (฿[\d,]+) · (\d+) saves?$", lambda m, tr: f"{tr(m[1])} · {m[2]} ชิ้น · {m[3]} · บันทึก {m[4]} ครั้ง"),
    (r"^([A-Za-z /]+) · (\d+)$", lambda m, tr: f"{tr(m[1])} · {m[2]}" if tr(m[1]) != m[1] else None),
    (r"^(\d+) drafts?$", lambda m, tr: f"ดราฟต์ {m[1]}"),
    (r"^\+(\d+) this month$", lambda m, tr: f"+{m[1]} เดือนนี้"),
    (r"^· (\d+)% share$", lambda m, tr: f"· ส่วนแบ่ง {m[1]}%"),
    (r"^Peak (฿[\d,]+)$", lambda m, tr: f"สูงสุด {m[1]}"),
    (r"^(\d+) links? broken$", lambda m, tr: f"ลิงก์เสีย {m[1]}"),
    (r"^Lazada price · updated (.+)$", lambda m, tr: f"ราคาจาก Lazada · อัปเดต {m[1]}"),
    (r"^Links open in (.+)\. Verified links were checked by our team\. We may earn a commission when you buy, at no extra cost to you\.$",
     lambda m, tr: f"ลิงก์จะเปิดใน {m[1].replace(' and ', ' และ ')} ลิงก์ที่ขึ้นว่าตรวจแล้ว ทีมเราเช็กแล้ว เว็บอาจได้ค่าคอมเมื่อคุณซื้อ โดยคุณไม่ต้องจ่ายเพิ่ม"),
    (r"^Before you post · version (\d+)$", lambda m, tr: f"ก่อนโพสต์ · ฉบับที่ {m[1]}"),
    (r"^When someone taps a shop link on your look and buys, the shop pays us a commission\. You get (\d+)% of it; we keep (\d+)% to run the site \(hosting, checking links, moderation\)\.$",
     lambda m, tr: f"เมื่อมีคนกดลิงก์ร้านในลุคของคุณแล้วซื้อ ร้านจะจ่ายค่าคอมให้เรา คุณได้ {m[1]}% เราเก็บ {m[2]}% ไว้ดูแลเว็บ (เซิร์ฟเวอร์ ตรวจลิงก์ ดูแลเนื้อหา)"),
    (r"^I've read this and I agree to the (\d+)/(\d+) commission split and these rules\.$",
     lambda m, tr: f"ฉันอ่านแล้ว และยอมรับการแบ่งค่าคอม {m[1]}/{m[2]} และกฎทั้งหมดนี้"),
    (r"^(\d+) percent to the poster, (\d+) percent to Taenglook$", lambda m, tr: f"{m[1]}% ให้คนโพสต์ {m[2]}% ให้ Taenglook"),
    (r"^Save looks, swipe to choose, and post your own outfits\. Posters get (\d+)% of the shop commission\.$",
     lambda m, tr: f"บันทึกลุค ปัดเลือกชุด และโพสต์ลุคของตัวเอง คนโพสต์ได้ {m[1]}% ของค่าคอมจากร้าน"),
    (r"^Swiping (.+)$", lambda m, tr: f"กำลังปัด {tr(m[1])}"),
    (r"^Use at least 8 characters, (.+)\.$", lambda m, tr: "ใช้อย่างน้อย 8 ตัว มีทั้งตัวอักษรและตัวเลข"),
    (r"^New password needs (.+)\.$", lambda m, tr: "รหัสผ่านใหม่ต้องมีอย่างน้อย 8 ตัว มีทั้งตัวอักษรและตัวเลข"),
]
PATTERNS = [(re.compile(p), f) for p, f in PATTERNS]

# Strings the JavaScript shows. {name} is filled in by T() in app.js.
JS = {
    "Pause": "หยุดเปลี่ยนรูป", "Play": "เปลี่ยนรูปต่อ",
    "Copied ✓": "คัดลอกแล้ว ✓", "Link copied": "คัดลอกลิงก์แล้ว", "Share": "แชร์",
    "Full-body photo · {i}/{n}": "รูปเต็มตัว · {i}/{n}", "Compare {n} selected": "เทียบ {n} ลุคที่เลือก",
    "Compare side by side": "เทียบกันแบบเคียงข้าง", "You can compare up to 4 looks.": "เทียบได้สูงสุด 4 ลุค",
    "{n} selected. Pick 2 to 4.": "เลือกแล้ว {n} ลุค เลือกได้ 2–4", "Keeping {keep} · dropping {drop}": "เก็บ {keep} · ตัดออก {drop}",
    "Piece {n}": "ชิ้นที่ {n}", "✓ Lazada detected": "✓ ลิงก์ Lazada",
    "✓ {shop} detected · add the name and price from the shop page": "✓ ลิงก์ {shop} · ใส่ชื่อกับราคาจากหน้าร้าน",
    "This link doesn't open a shop item.": "ลิงก์นี้ไม่ใช่หน้าสินค้า", "{total} · {n} pcs": "{total} · {n} ชิ้น",
    "✓ {shop} short link · opening it…": "✓ ลิงก์สั้น {shop} · กำลังเปิด…", "✓ Lazada detected · getting the price…": "✓ ลิงก์ Lazada · กำลังดึงราคา…",
    "✓ {shop} detected": "✓ ลิงก์ {shop}",
    "We couldn't open this short link. Copy the item's full address instead.": "เปิดลิงก์สั้นนี้ไม่ได้ ลองคัดลอกลิงก์เต็มของสินค้าแทน",
    "✓ Lazada link · couldn't get the price, please type it": "✓ ลิงก์ Lazada · ดึงราคาไม่ได้ ใส่ราคาเองนะ",
    "✓ Lazada price is {price} · you typed a different price": "✓ ราคาใน Lazada คือ {price} · คุณใส่ราคาไม่ตรง",
    "✓ Price from Lazada: {price}{stock} · change it if it's different": "✓ ราคาจาก Lazada: {price}{stock} · แก้ได้ถ้าไม่ตรง",
    " · out of stock": " · สินค้าหมด", "Up to 8 pieces per look.": "ลุคหนึ่งใส่ได้สูงสุด 8 ชิ้น", "Remove": "เอาออก",
    "Your browser opened only some tabs. Tap Shop next to each piece to open the rest.": "",
    "{title}, {total} total": "{title} ราคารวม {total}", "{pieces} pieces · {size} · {shops}": "{pieces} ชิ้น · {size} · {shops}",
    "Like at least 2 looks to compare them.": "กดชอบอย่างน้อย 2 ลุคก่อน ถึงจะเทียบได้",
    "Save look": "บันทึกลุค", "Saved look": "บันทึกแล้ว",
}


# ------------------------------------------------------------------ choosing the language
def current_lang():
    if "lang" in g:
        return g.lang
    lang = request.cookies.get(COOKIE)
    if lang not in LANGS:
        lang = request.accept_languages.best_match(LANGS, default="en") or "en"
    g.lang = lang
    return lang


def tr(text, cap=False):
    """Thai for one piece of UI text, or the text unchanged."""
    key = " ".join(text.split())
    if key in TH:
        return TH[key]
    if cap and key[:1].islower() and key[:1].upper() + key[1:] in TH:
        return TH[key[:1].upper() + key[1:]]
    for rx, fn in PATTERNS:
        m = rx.match(key)
        if m:
            out = fn(m, tr)
            if out:
                return out
    return text


_ATTR = re.compile(r'(\s(?:placeholder|aria-label|title|alt|data-confirm|data-label-on|data-label-off)=")([^"]*)(")')
_SKIP = re.compile(r"(<script\b.*?</script>|<style\b.*?</style>|<textarea\b.*?</textarea>|<svg\b.*?</svg>)", re.S | re.I)


def _unescape(s):
    return s.replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">")


def _escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _text(m, group=1):
    raw = m.group(group)
    core = raw.strip()
    if not core or not any(c.isalpha() for c in core):
        return raw
    out = tr(_unescape(core))
    if out == _unescape(core):
        return raw
    lead = raw[: len(raw) - len(raw.lstrip())]
    trail = raw[len(raw.rstrip()):]
    return f"{lead}{_escape(out)}{trail}"


def _attr(m):
    val = _unescape(m.group(2))
    out = tr(val) if val.strip() else val
    if out == val:
        return m.group(0)
    return m.group(1) + _escape(out).replace('"', "&quot;") + m.group(3)


_ANY = re.compile(_SKIP.pattern + r"|(?<=>)([^<>]+)(?=<)", re.S | re.I)


def _any(m):
    if m.group(1):  # <script>, <style>, <textarea>, <svg>: leave alone
        return m.group(0)
    return _text(m, 2)


def translate_html(html):
    out = _ATTR.sub(_attr, _ANY.sub(_any, html))
    return out.replace('<html lang="en">', '<html lang="th">', 1)


def js_dictionary():
    # </ must not end the <script> block early
    return json.dumps({k: v for k, v in JS.items() if v}, ensure_ascii=False).replace("</", "<\\/")


def init_app(app):
    app.jinja_env.globals["current_lang"] = current_lang
    app.jinja_env.globals["js_i18n"] = js_dictionary

    @app.get("/lang/<code>")
    def set_lang(code):
        from flask import redirect
        from .security import safe_next

        resp = redirect(safe_next(request.args.get("next")) or "/")
        if code in LANGS:
            resp.set_cookie(COOKIE, code, max_age=60 * 60 * 24 * 365, samesite="Lax")
        return resp

    @app.after_request
    def translate_response(resp):
        if (resp.mimetype == "text/html" and not resp.direct_passthrough and resp.status_code < 300
                or resp.mimetype == "text/html" and resp.status_code >= 400 and not resp.direct_passthrough):
            try:
                if current_lang() == "th":
                    resp.set_data(translate_html(resp.get_data(as_text=True)))
            except RuntimeError:
                pass
        resp.vary.add("Cookie")
        return resp
