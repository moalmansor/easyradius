# connect

Checked: CoovaChilli 1.6، من الشيفرة المصدرية

على الجهاز الذي يعمل عليه CoovaChilli.

1. اكتب هذه الأسطر في ‎/etc/chilli/config.
   ```
   HS_RADIUS={server_address}
   HS_RADIUS2={server_address}
   HS_RADSECRET={device_password}
   HS_COAPORT=3799
   HS_DEFINTERIMINTERVAL={interim_seconds}
   ```
2. أعد تشغيله.
   ```
   service chilli restart
   ```
3. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> يذكر سطران الخادم نفسه لأن CoovaChilli لا يعمل بواحد فقط.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
2. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
