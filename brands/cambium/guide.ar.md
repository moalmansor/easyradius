# connect

Checked: من منتدى الشركة

في cnMaestro أو صفحة نقطة الوصول نفسها.

1. افتح إعدادات اسم شبكتك (WLAN) ← AAA Servers.
2. تحت «Authentication Server» أدخل هذا الخادم.
   - Host: `{server_address}`
   - Secret: `{device_password}`
   - Port: `1812`
3. تحت «Accounting Server» أدخله مرة أخرى واختر «Start-Interim-Stop».
   - Host: `{server_address}`
   - Secret: `{device_password}`
   - Port: `1813`
   - Interim Update Interval: `{interim_seconds}`
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (Guest Access).

1. في الـ WLAN نفسها افتح «Guest Access» وفعّله واختر «RADIUS» كسياسة دخول.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. في «Guest Access» اترك خيار الفتح عند تعذر الوصول إلى الخادم متوقفًا إن ظهر في إصدارك.
2. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
