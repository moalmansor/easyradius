# connect

Checked: OpenWrt 24.10، من وثائق المشروع

في صفحة OpenWrt ‏(LuCI).

1. النسخة الصغيرة من برنامج الـ Wi-Fi لا تدعم حسابات الشركة. استبدلها من سطر الأوامر.
   ```
   opkg update && opkg remove wpad-basic-mbedtls && opkg install wpad-mbedtls
   ```
2. افتح Network ← Wireless ← Edit ← Wireless Security واختر WPA2-EAP أو WPA3-EAP.
3. أدخل هذا الخادم مرتين: للدخول وللـ accounting.
   - RADIUS Authentication Server: `{server_address}`
   - RADIUS Authentication Port: `1812`
   - RADIUS Authentication Secret: `{device_password}`
   - RADIUS Accounting Server: `{server_address}`
   - RADIUS Accounting Port: `1813`
   - RADIUS Accounting Secret: `{device_password}`
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> تستخدم أحدث الإصدارات الأمر apk بدلًا من opkg.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. لا نعرف لدى هذه العلامة إعدادًا لهذا الأمر، فلا حاجة لتغيير شيء. سجّل هنا أنه يرفض.
2. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
