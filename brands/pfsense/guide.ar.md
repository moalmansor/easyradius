# connect

Checked: من الشيفرة المصدرية للبرنامج

في صفحة pfSense.

1. افتح System ← User Manager ← Authentication Servers ← Add.
   - Descriptive name: `EasyRADIUS`
   - Type: `RADIUS`
   - Protocol: `PAP`
   - Hostname or IP address: `{server_address}`
   - Shared Secret: `{device_password}`
   - Services offered: `Authentication and Accounting`
   - Authentication port: `1812`
   - Accounting port: `1813`
2. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> تحتاج pfSense Plus 26.03 أو أحدث للطلبات المحمية. مع إصدار أقدم ستظهر في هذه الصفحة عبارة «طريقة قديمة أقل أمانًا».

# connect@opnsense

Checked: من الشيفرة المصدرية للبرنامج

في صفحة OPNsense.

1. افتح System ← Access ← Servers ← Add.
   - Descriptive name: `EasyRADIUS`
   - Type: `Radius`
   - Hostname or IP address: `{server_address}`
   - Shared Secret: `{device_password}`
   - Services offered: `Authentication and Accounting`
   - Authentication port: `1812`
   - Accounting port: `1813`
2. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> تحتاج OPNsense 25.1.5 أو أحدث للطلبات المحمية. لا تختر EasyRADIUS في System ← Settings ← Administration: يسأل OPNsense بالطريقة نفسها عن مديريه وعن مستخدمي VPN، فلا يستطيع هذا الخادم التمييز بينهم.

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (Captive Portal).

1. افتح Services ← Captive Portal ← منطقتك. اختر «Use an Authentication backend» ثم EasyRADIUS.
2. فعّل «Reauthenticate connected users every minute» والـ accounting مع «Interim» و «Per-user bandwidth restrictions».

# guest_login@opnsense

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (Captive Portal).

1. افتح Services ← Captive Portal ← Administration ← منطقتك واختر EasyRADIUS تحت «Authenticate using» و «Accounting».

# vpn

نفّذ هذا إذا كان الاتصال عبر OpenVPN.

1. في إعدادات خادم OpenVPN اختر EasyRADIUS في «Backend for authentication».

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
2. احتفظ بحساب خاص بك داخل الراوتر لتتمكن دائمًا من فتح صفحته. لا تستخدم هذا الخادم أبدًا لمديري الراوتر نفسه.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
