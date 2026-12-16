## Payment Guard para ERPNext

Comprobaciones gratuitas antes de pagar a un proveedor. Payment Guard revisa las facturas de compra (Purchase
Invoice) y las entradas de pago salientes (Payment Entry) y avisa, con el motivo y las cifras, cuando algo merece
una segunda mirada:

- **Factura de proveedor duplicada**: otra factura de compra del mismo proveedor con el mismo número de factura del
  proveedor (`bill_no`, comparado sin espacios, signos, mayúsculas ni ceros a la izquierda, de modo que
  «F-2026/0042» y «f2026 42» coinciden), o con el mismo total y fechas de factura separadas por pocos días.
- **Cuenta bancaria del proveedor cambiada poco antes de un pago**: la cuenta bancaria (Bank Account) a la que va
  el pago se añadió, o cambió su IBAN o su número, menos de N días antes del pago, y el proveedor tenía otra cuenta
  antes. Es el patrón habitual del fraude de suplantación de proveedor. ERPNext guarda cada cambio de una cuenta
  bancaria como una versión (Version) y Payment Guard lee ese historial.
- **Pago en fin de semana o festivo**: una entrada de pago fechada en sábado, domingo o un día de la lista de
  festivos (Holiday List) elegida en los ajustes (por defecto, la de la empresa).
- **Importe inusual**: una factura de más de N veces la mediana de las facturas anteriores validadas del proveedor.

Es la versión para ERPNext de nuestra aplicación gratuita de Odoo del mismo nombre, con las mismas reglas y los
mismos textos.

### Lo que nunca hace

- No bloquea nada, salvo que active «Bloquear el envío en lugar de avisar» en los ajustes de Payment Guard.
- No envía nada fuera de ERPNext: ningún servicio externo, nada de IA, ninguna telemetría, ninguna clave.
- No modifica facturas, pagos ni cuentas bancarias. Solo muestra mensajes y, en los documentos validados, guarda
  un aviso de Payment Guard (Payment Guard Alert) para revisarlo.

### Dónde se ve

- Al guardar, un mensaje naranja en la factura de compra o en la entrada de pago.
- Al validar, el mismo mensaje y un **aviso de Payment Guard** (estado Abierto, Revisado o Descartado, con el
  motivo, el importe en juego, los documentos relacionados y una nota de revisión). La lista se filtra por
  comprobación, proveedor o estado.
- **Ajustes de Payment Guard** (doctype único): activar o desactivar cada comprobación, fijar los umbrales,
  elegir la lista de festivos y decidir si se bloquea el envío en lugar de avisar.

Los mensajes salen en español o en inglés según el idioma del usuario. Las etiquetas de la interfaz tienen
traducción al español en `payment_guard/locale/es.po`.

### Compatibilidad

Dos ramas, una por versión: `version-15` para Frappe y ERPNext 15, y `version-16` para Frappe y ERPNext 16. El
código es el mismo en las dos; solo cambian las versiones declaradas y la CI. Las pruebas de bench pasan en las dos
(diciembre de 2026: Frappe 15.131 con ERPNext 15, y Frappe 16.66 con ERPNext 16). En la 16, las pruebas necesitan
además la aplicación `payments` de Frappe, porque ERPNext 16 crea con ella sus registros de prueba; Payment Guard no
la usa.

### Instalación con bench

```bash
cd frappe-bench
bench get-app https://github.com/clearbuild-labs/payment_guard --branch version-15
bench --site su-sitio install-app payment_guard
bench --site su-sitio migrate
bench build --app payment_guard
```

Al instalarla se guardan los ajustes con sus valores por defecto, así que las comprobaciones funcionan desde la
primera factura. Después conviene abrir **Ajustes de Payment Guard** para revisar los umbrales y la lista de
festivos. Necesita `erpnext`. Al desinstalarla se borran sus dos doctypes y sus registros, y nada más.

### Pruebas

- La lógica está en funciones puras (`payment_guard/rules.py`) y los eventos en `payment_guard/events.py`.
- **Dentro de un bench** (con un sitio de pruebas con ERPNext). Las pruebas crean un proveedor, facturas de compra,
  cuentas bancarias y entradas de pago, los validan y comprueban el aviso que deja cada comprobación:

  ```bash
  bench --site test_site set-config allow_tests true
  bench --site test_site run-tests --app payment_guard
  ```

### Licencia

MIT. Consulte `license.txt`. Hecha por Clearbuild Labs (https://clearbuildlabs.com).
