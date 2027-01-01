# connect

Checked: لوحة Meraki، من وثائق الشركة

في لوحة Meraki.

1. افتح Wireless ← Access control واختر اسم شبكتك.
2. تحت «RADIUS servers» اختر «Add server».
   - Host IP or FQDN: `{server_address}`
   - Auth port: `1812`
   - Secret: `{device_password}`
3. تحت «RADIUS accounting servers» أضفه مرة أخرى.
   - Host IP or FQDN: `{server_address}`
   - Acct port: `1813`
   - Secret: `{device_password}`
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> كل نقطة وصول تسأل بنفسها، فأضف كل واحدة هنا بعنوانها. أما صفحة الضيوف فتسأل عنها سحابة Meraki عبر الإنترنت: يجب عندها أن يكون هذا الخادم متاحًا للعناوين المذكورة في اللوحة تحت Help ← Firewall info.

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (تسميها Meraki «Splash page»).

1. في Wireless ← Access control تحت «Splash page» اختر «Sign-on with» ← «my RADIUS server».
2. أدخل هذا الخادم في القائمة التي تظهر.
   - Host: `{server_address}`
   - Secret: `{device_password}`
   - Port: `1812`

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. الشبكة الآمنة: في Wireless ← Access control ← RADIUS ابحث عن «Failover policy» واتركه على «Deny access».
2. صفحة الضيوف: اضبط «Controller disconnection behavior» على «Restricted».
3. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
4. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
