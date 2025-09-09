import ast
import json
import argparse
import sys
import builtins

class Anonymizer(ast.NodeTransformer):
    """
    Ein AST-Transformer, der einen Python-Codebaum durchläuft, um ihn zu anonymisieren.
    Ziel ist die maximale Verschleierung für die Analyse durch eine LLM.
    Der resultierende Code ist NICHT zwangsläufig lauffähig.
    """
    def __init__(self):
        self.counter = 0
        self.mapping = {}
        # Eine Liste von Namen, die nicht anonymisiert werden sollen
        self.builtins_and_keywords = set(dir(builtins))
        self.builtins_and_keywords.add('self')
        self.builtins_and_keywords.add('__name__')
        self.builtins_and_keywords.add('__main__')


    def _get_new_name(self, original_name, type_char):
        """Generiert einen neuen, eindeutigen Namen und speichert die Zuordnung."""
        if original_name in self.builtins_and_keywords:
            return original_name

        if original_name in self.mapping:
            return self.mapping[original_name]

        new_name = f"t_{self.counter}_{type_char}"
        self.mapping[original_name] = new_name
        self.counter += 1
        return new_name

    # NEU: Behandelt Funktionsaufrufe, um Keyword-Argumente zu entfernen
    def visit_Call(self, node):
        """
        Besucht Funktionsaufrufe. Wandelt Keyword-Argumente in Positionsargumente um,
        um die ursprünglichen Parameternamen zu verbergen.
        z.B. t_1_f(value=t_2_v) wird zu t_1_f(t_2_v).
        """
        # Zuerst alle Kind-Knoten (Funktionsname, Argumente) besuchen, um sie zu anonymisieren
        self.generic_visit(node)
        
        # Iteriere über alle Keyword-Argumente
        if node.keywords:
            for keyword in node.keywords:
                # Füge den Wert des Keyword-Arguments zur Liste der Positionsargumente hinzu
                node.args.append(keyword.value)
            # Leere die Liste der Keyword-Argumente
            node.keywords = []
            
        return node

    # NEU: Behandelt f-strings als einzelne, undurchsichtige Einheit
    def visit_JoinedStr(self, node):
        """
        Anonymisiert einen gesamten f-string, indem er als einzelnes Literal behandelt wird.
        Er wird durch einen neuen Variablennamen ersetzt, und der ursprüngliche f-string
        wird in der Mapping-Datei gespeichert.
        """
        # Rekonstruiere den ursprünglichen f-string-Quellcode aus dem AST-Knoten
        try:
            original_fstring_source = ast.unparse(node)
        except Exception:
            # Fallback für komplexe Fälle, obwohl unparse robust sein sollte
            original_fstring_source = "f'...complex_fstring...'"
        
        # Hole einen neuen anonymen Namen für diesen f-string
        new_var_name = self._get_new_name(original_fstring_source, 's')
        
        # Ersetze den gesamten JoinedStr-Knoten durch einen einfachen Namensknoten
        return ast.Name(id=new_var_name, ctx=ast.Load())

    def visit_Constant(self, node):
        """Besucht Konstanten und ersetzt String-Literale durch einen Variablennamen."""
        if isinstance(node.value, str):
            original_string = node.value
            new_var_name = self._get_new_name(original_string, 's')
            # Ersetze den konstanten String durch einen Verweis auf die Variable
            return ast.Name(id=new_var_name, ctx=ast.Load())
        return node

    # GEÄNDERT: Entfernt die Logik zum Einfügen von String-Definitionen
    def visit_Module(self, node):
        """
        Besucht das Hauptmodul (die gesamte Datei).
        Entfernt den Docstring des Moduls.
        """
        # Modul-Docstring entfernen
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
            node.body.pop(0)
            
        # Den gesamten Baum durchlaufen, um alle anderen Knoten zu transformieren
        self.generic_visit(node)

        # Die Logik zum Hinzufügen von String-Zuweisungen wurde absichtlich entfernt,
        # um die Verschleierung zu maximieren.
        
        return node

    # --- Die restlichen visit-Methoden bleiben unverändert ---

    def visit_ClassDef(self, node):
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
            node.body.pop(0)
        node.name = self._get_new_name(node.name, 'c')
        self.generic_visit(node)
        return node

    def visit_FunctionDef(self, node):
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
            node.body.pop(0)
        is_method = node.args.args and node.args.args[0].arg == 'self'
        type_char = 'm' if is_method else 'f'
        node.name = self._get_new_name(node.name, type_char)
        for arg in node.args.args:
            arg.arg = self._get_new_name(arg.arg, 'p')
        self.generic_visit(node)
        return node

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Load, ast.Store)):
            if node.id in self.mapping:
                node.id = self.mapping[node.id]
            elif node.id not in self.builtins_and_keywords:
                node.id = self._get_new_name(node.id, 'v')
        return node

    def visit_Attribute(self, node):
        self.visit(node.value)
        if node.attr not in self.builtins_and_keywords:
            node.attr = self._get_new_name(node.attr, 'v')
        return node

    def visit_Assign(self, node):
        self.visit(node.value)
        for target in node.targets:
            if isinstance(target, ast.Name):
                target.id = self._get_new_name(target.id, 'v')
            elif isinstance(target, ast.Attribute):
                 target.attr = self._get_new_name(target.attr, 'v')
                 self.visit(target.value)
        return node
        
    def visit_For(self, node):
        if isinstance(node.target, ast.Name):
            node.target.id = self._get_new_name(node.target.id, 'v')
        self.generic_visit(node)
        return node

    def visit_alias(self, node):
        if node.asname:
            node.asname = self._get_new_name(node.asname, 'a')
        return node


def main():
    """Hauptfunktion zum Parsen, Anonymisieren und Speichern."""
    parser = argparse.ArgumentParser(
        description="Analysiert ein Python-Skript, entfernt Kommentare und anonymisiert den Code."
    )
    parser.add_argument("filepath", help="Der Pfad zum zu analysierenden Python-Skript.")
    args = parser.parse_args()

    try:
        with open(args.filepath, 'r', encoding='utf-8') as f:
            source_code = f.read()
    except FileNotFoundError:
        print(f"Fehler: Die Datei '{args.filepath}' wurde nicht gefunden.", file=sys.stderr)
        sys.exit(1)

    # ... (Rest der main Funktion bleibt identisch) ...
    try:
        tree = ast.parse(source_code)
    except SyntaxError as e:
        print(f"Fehler: Die Datei enthält einen Syntaxfehler und kann nicht geparst werden: {e}", file=sys.stderr)
        sys.exit(1)

    anonymizer = Anonymizer()
    transformed_tree = anonymizer.visit(tree)
    ast.fix_missing_locations(transformed_tree)

    anonymized_code = ast.unparse(transformed_tree)

    try:
        with open("anonymized_output.py", 'w', encoding='utf-8') as f:
            f.write(anonymized_code)
        
        with open("mapping.json", 'w', encoding='utf-8') as f:
            json.dump(anonymizer.mapping, f, indent=2, ensure_ascii=False)
            
        print("Anonymisierung erfolgreich abgeschlossen.")
        print("-> Anonymisierter Code wurde in 'anonymized_output.py' gespeichert.")
        print("-> Die Namenszuordnung wurde in 'mapping.json' gespeichert.")
        
    except Exception as e:
        print(f"Fehler beim Schreiben der Ausgabedateien: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
