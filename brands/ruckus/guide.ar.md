# connect

Checked: غير مؤكد من وثائق الشركة

في SmartZone أو Unleashed أو Ruckus One.

1. Unleashed: من Admin & Services ← Services ← AAA Servers ← Create New. SmartZone: من Security ← Authentication ← Create.
   - Name: `EasyRADIUS`
   - Type: `RADIUS`
   - Auth Method: `PAP`
2. أدخل هذا الخادم.
   - IP Address: `{server_address}`
   - Shared Secret: `{device_password}`
   - Port: `1812`
3. أنشئ إدخالًا ثانيًا من نوع «RADIUS Accounting».
   - IP Address: `{server_address}`
   - Shared Secret: `{device_password}`
   - Port: `1813`
   - Interim-Update Interval: `{interim_minutes} min`
4. في اسم شبكتك اختر الإدخالين.
5. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (تسميها Ruckus «Hotspot» أو «WISPr»).

1. أنشئ خدمة «Hotspot» واختر «EasyRADIUS» كخادم للدخول وللـ accounting.
2. اختر هذه الخدمة في شبكة الضيوف.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. لا نعرف لدى هذه العلامة إعدادًا لهذا الأمر، فلا حاجة لتغيير شيء. سجّل هنا أنه يرفض.
2. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
