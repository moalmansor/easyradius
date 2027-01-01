# connect

Checked: من وثائق FreeRADIUS و Huawei العامة؛ حد السرعة غير مؤكد

على وحدة تحكم أو سويتش أو نقطة وصول من Huawei. ادخل إلى سطر الأوامر والصق الأسطر.

1. أخبر الجهاز بعنوان هذا الخادم.
   ```
   system-view
   radius-server template easyradius
    radius-server shared-key cipher {device_password}
    radius-server authentication {server_address} 1812
    radius-server accounting {server_address} 1813
    quit
   ```
2. استخدمه للمستخدمين.
   ```
   aaa
    authentication-scheme easyradius
     authentication-mode radius
     quit
    accounting-scheme easyradius
     accounting-mode radius
     accounting realtime {interim_minutes}
     quit
    quit
   ```
3. اختر المخططين والقالب في ملف الدخول الخاص بالـ Wi-Fi أو المنفذ.
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. لا تضف «authentication event authen-server-down action authorize» للضيوف.
2. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
