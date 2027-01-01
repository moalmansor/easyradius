# connect

Checked: UniFi Network 10، من أدلة منشورة

في تطبيق UniFi Network.

1. افتح Settings ← Profiles ← RADIUS واختر «Create New».
   - Name: `EasyRADIUS`
2. تحت «Authentication Servers» أدخل هذا الخادم ثم اضغط Add.
   - IP Address: `{server_address}`
   - Port: `1812`
   - Shared Secret: `{device_password}`
3. فعّل «Accounting» وأدخله مرة أخرى.
   - IP Address: `{server_address}`
   - Port: `1813`
   - Shared Secret: `{device_password}`
   - Interim Update Interval: `{interim_seconds}`
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> كل نقطة وصول تسأل بنفسها. أضف كل نقطة وصول هنا بعنوانها، واستخدم كلمة المرور نفسها للجميع لأن UniFi لديه حقل واحد لها.

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (يسميها UniFi «Hotspot»).

1. افتح Hotspot ← Landing Page ← Authentication وفعّل «RADIUS».
2. اختر الملف الذي أنشأته وطريقة الدخول.
   - Profile: `EasyRADIUS`
   - Authentication Type: `MS-CHAPv2`
3. هنا يسأل تطبيق UniFi نفسه. أضف أيضًا الجهاز الذي يعمل عليه كجهاز هنا.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. لا نعرف لدى هذه العلامة إعدادًا لهذا الأمر، فلا حاجة لتغيير شيء. سجّل هنا أنه يرفض.
2. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
