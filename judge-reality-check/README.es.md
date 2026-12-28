# judge-reality-check

[English](README.md)

**Tu juez LLM coincide contigo el 94 % de las veces. Un juez que dijera siempre PASA sacaría un 98 %.**

Me pasó a mí. Hice un [asistente de compras con IA](https://github.com/hsmarinbaixauli/tefra-asistente-demo) y calibré un juez para evaluarlo. En 14 casos nuevos coincidió con mis etiquetas en 92 de 98 celdas. Pintaba bien hasta que conté los fallos: solo 2 de los 14 casos tenían alguno, y el juez detectó 1.

Esto es una skill para agentes, con un script de Python normal, que lo detecta antes de que publiques la cifra.

## Qué busca

| Trampa | Qué hace |
|---|---|
| Medir con los casos con los que ajustaste el juez | Lleva un registro de casos gastados y los muestra aparte |
| Casi ningún fallo real en la muestra | Cuenta los fallos detectados y compara con un juez que responde siempre lo mismo |
| Etiquetas que se van acercando al juez | Compara tus primeras etiquetas con las actuales, frente al mismo juez |
| Probar jueces hasta que uno salga bien | Avisa si ya se midieron otros veredictos con los mismos casos limpios |

Termina con uno de cuatro veredictos: **RELIABLE** (fiable), **DOUBTFUL** (dudoso), **NOT PROVEN** (sin demostrar) o **DO NOT USE** (no lo uses). La regla está fijada en el código, así que nadie la elige después de ver el resultado.

## Cómo se usa

**Como skill** en Claude Code, Codex, Cursor y otros:

```bash
npx skills add hsmarinbaixauli/judge-reality-check
```

O copia la carpeta interior `judge-reality-check/` en `~/.claude/skills/`. Después pregunta: *«¿Me puedo fiar de este juez? Mis etiquetas están en human.csv y sus veredictos en judge.json»*.

**Por separado** (Python 3.9 o posterior, sin dependencias, sin clave de API y sin conexión):

```bash
cd judge-reality-check
python scripts/check_judge.py spend --ledger ledger.json --cases ajuste.csv --reason "ajusté el prompt"
python scripts/check_judge.py check --ledger ledger.json --labels human.csv --judge judge.json
```

Con `--gate`, un trabajo de CI falla si el juez no es fiable. Hay datos reales para probarlo en [`examples/tefra`](judge-reality-check/examples/tefra).

## Qué no hace

No ejecuta ni escribe el juez, no trabaja con notas del 1 al 5 y no compara a varios etiquetadores. Para eso están [judge-checker](https://github.com/Boulea7/judge-checker) y las [evals-skills](https://github.com/hamelsmu/evals-skills) de Hamel Husain. Esto cubre una sola cosa: si la cifra que vas a dar significa lo que parece.

Los umbrales (90 %, al menos 10 fallos y 10 aciertos) son un punto de partida razonable, no un estándar.

Hecho con Claude. Licencia MIT.
