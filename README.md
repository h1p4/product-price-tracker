# product-price-tracker

Sigue el precio de productos en tiendas web desde la terminal, guarda el historial
en SQLite y avisa cuando un precio baja hasta tu objetivo. Solo usa la librería
estándar de Python.

## Características

- Detecta el precio en los datos que muchas tiendas ya publican: JSON-LD
  (schema.org), metaetiquetas Open Graph y microdatos.
- Permite indicar una expresión regular para páginas sin esos datos.
- Entiende formatos como `1.299,99 €`, `$1,299.99` o `1 299,00`.
- Muestra cuánto sube o baja respecto al último registro.
- Exporta el historial a CSV.
- Respeta `robots.txt` (también en redirecciones) y su `Crawl-delay`, y espera
  5 segundos entre páginas del mismo sitio.

## Instalación

Requiere Python 3.8 o superior. No hay dependencias que instalar.

```bash
git clone https://github.com/h1p4/product-price-tracker.git
cd product-price-tracker
python price_tracker.py --help
```

## Uso

```bash
# Añadir un producto, con precio objetivo opcional
python price_tracker.py add "Teclado" https://shop.example.com/teclado --target 80

# Consultar y registrar los precios (todos, o solo el producto 1)
python price_tracker.py check
python price_tracker.py check 1 --delay 10

# Ver los productos y el historial
python price_tracker.py list
python price_tracker.py history 1
python price_tracker.py history 1 --csv teclado.csv

# Eliminar un producto y su historial
python price_tracker.py remove 1
```

Ejemplo de salida de `check`:

```text
[1] Teclado: 75.00 EUR (baja -25.00, -25.0%)
    ¡Precio objetivo alcanzado! (<= 80)
```

Si no se detecta el precio, indica una expresión regular. Se usa el primer grupo:

```bash
python price_tracker.py add "Ratón" https://shop.example.com/raton --pattern 'class="price">([^<]+)'
```

Los datos se guardan en `prices.db`, en la carpeta actual. Para usar otro archivo,
pon `--db ruta/archivo.db` antes del comando. Las fechas se guardan en UTC.

Para un seguimiento periódico, programa `check` con cron o el Programador de tareas
de Windows. Una o dos veces al día suele bastar.

### Códigos de salida

| Código | Significado |
| --- | --- |
| 0 | Todo correcto |
| 1 | Falló la consulta de algún producto |
| 2 | Error de uso, de datos o de archivos |

## Limitaciones

- No ejecuta JavaScript: si la tienda carga el precio dinámicamente, puede no encontrarlo.
- No intenta evitar bloqueos ni CAPTCHA. Si no se puede leer `robots.txt`
  (salvo que no exista), no descarga la página.
- Con texto libre, `1.299` se interpreta como mil doscientos noventa y nueve.
- Revisa los términos de uso de cada sitio antes de seguir sus precios.

## Tests

```bash
python -m unittest discover -v
```

Usan directorios temporales y respuestas simuladas; no acceden a la red.

## Licencia

[MIT](LICENSE)
