# connect

Checked: RouterOS 7، من وثائق الشركة

في WinBox أو صفحة الراوتر. أسرع طريقة: افتح «New Terminal» والصق هذه الأسطر.

1. أخبر الراوتر بعنوان هذا الخادم.
   ```
   /radius add address={server_address} secret="{device_password}" service=hotspot,ppp,wireless,dot1x timeout=3s
   ```
2. أو يدويًا: قائمة RADIUS ثم الزر +. فعّل hotspot و ppp و wireless و dot1x، ولا تفعّل login.
   - Address: `{server_address}`
   - Secret: `{device_password}`
   - Authentication Port: `1812`
   - Accounting Port: `1813`
   - Timeout: `3000 ms`
3. اسمح لهذا الخادم بقطع اتصال المستخدمين عند الحاجة.
   ```
   /radius incoming set accept=yes port=3799
   ```
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> استخدم RouterOS 7.15 أو أحدث. الإصدارات الأقدم لا تستطيع إرسال الطلبات المحمية.

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (تسميها MikroTik «HotSpot»).

1. إذا لم يوجد HotSpot بعد: القائمة IP ← Hotspot ← زر «Hotspot Setup»، واتبع أسئلته.
2. اجعل الـ HotSpot يسأل هذا الخادم ويرسل تقريرًا كل 5 دقائق.
   ```
   /ip hotspot profile set [find] use-radius=yes radius-accounting=yes radius-interim-update={interim_seconds}s login-by=http-pap,https
   ```
3. أو يدويًا: IP ← Hotspot ← Server Profiles ← ملفك ← تبويب RADIUS ← فعّل «Use RADIUS».

# vpn

نفّذ هذا إذا كان الاتصال عبر VPN ‏(L2TP أو SSTP أو PPTP أو OpenVPN).

1. اجعل الـ VPN يسأل هذا الخادم.
   ```
   /ppp aaa set use-radius=yes accounting=yes interim-update={interim_seconds}s
   ```
2. اسمح فقط بطريقة الدخول الأكثر أمانًا.
   ```
   /ppp profile set [find] use-encryption=yes
   /interface l2tp-server server set authentication=mschap2
   ```

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
2. لا تضف مستخدمين عاديين إلى قائمة الراوتر نفسه (IP ← Hotspot ← Users أو PPP ← Secrets). فالراوتر يبحث هناك أولًا، وسيدخل هؤلاء دون قواعدك.
3. احتفظ بحساب خاص بك داخل الراوتر لتتمكن دائمًا من فتح صفحته. لا تستخدم هذا الخادم أبدًا لمديري الراوتر نفسه.
