# connect

Checked: سلسلة GWN، من وثائق الشركة

في صفحة GWN أو GWN Manager أو GDMS Networking.

1. افتح اسم شبكتك (SSIDs) واختر WPA2 أو WPA3 Enterprise، أو افتح صفحة ملف RADIUS إن وُجدت في إصدارك.
2. أدخل هذا الخادم.
   - RADIUS Server Address: `{server_address}`
   - RADIUS Server Secret: `{device_password}`
   - RADIUS Server Port: `1812`
3. فعّل أيضًا «Accounting» بالعنوان وكلمة المرور نفسيهما. من دونه لا يستطيع هذا النظام معرفة المتصلين الآن، ويكون «عدد الأجهزة معًا» أقل دقة.
   - RADIUS Accounting Server Port: `1813`
   - Accounting update interval: `{interim_seconds}`
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (Captive Portal).

1. افتح Captive Portal ← Policy وأضف سياسة.
   - Authentication Type: `RADIUS Authentication`
   - RADIUS Server Address: `{server_address}`
   - RADIUS Server Port: `1812`
   - RADIUS Server Secret: `{device_password}`
   - RADIUS Authentication Method: `PAP`
2. اختر هذه السياسة في شبكة الضيوف.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. في سياسة صفحة الدخول اترك «Failsafe Mode» متوقفًا. وإلا فسيدخل الضيوف عند توقف هذا الخادم.
2. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
