# connect

Checked: Aruba Central 2.5، من وثائق الشركة

في Aruba Central.

1. اختر مجموعتك ثم Devices ← Access Points ← Config ← Security ← Authentication Servers واضغط +.
2. اختر RADIUS وأدخل هذا الخادم.
   - IP Address: `{server_address}`
   - Shared Key: `{device_password}`
   - Auth Port: `1812`
   - Accounting Port: `1813`
   - Dynamic Authorization: `On`
3. في WLANs ← اسم شبكتك ← Security اختره كخادم أساسي وفعّل الـ accounting.
   - Accounting Interval: `{interim_minutes} min`
4. لحدود السرعة: تحت Security ← Roles أنشئ دورًا لكل باقة بالاسم نفسه وأضف «Bandwidth contract».
5. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (captive portal).

1. في WLANs ← شبكة الضيوف ← Security اختر «Visitors» و «Internal – Authenticated» وهذا الخادم كخادم أساسي.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. في إعدادات أمان شبكة الضيوف اترك «السماح بالإنترنت عند توقف الخادم» متوقفًا.
2. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
