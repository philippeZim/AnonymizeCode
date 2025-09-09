
import ast
import json
import argparse
import sys

class DeAnonymizer(ast.NodeTransformer):
    """
    Ein AST-Transformer, der einen anonymisierten Python-Codebaum durchläuft,
    um ihn mithilfe einer Mapping-Datei zu rekonstruieren.
    """
    def __init__(self, mapping):
        # Wir benötigen das Mapping in umgekehrter Form: {anonym: original}
        self.reverse_mapping = {v: k for k, v in mapping.items()}

    def visit_Name(self, node):
        """
        Besucht Namensknoten. Dies ist die wichtigste Methode, da sie
        Variablen, Funktionsaufrufe und die Platzhalter für Strings/f-strings behandelt.
        """
        if node.id in self.reverse_mapping:
            original_value = self.reverse_mapping[node.id]
            
            # Fall 1: Der ursprüngliche Wert war ein f-string
            # Wir erkennen dies, indem wir prüfen, ob der String mit f' oder f" beginnt.
            if original_value.startswith(("f'", 'f"')):
                try:
                    # Parse den f-string-Code zurück in einen AST-Knoten (JoinedStr)
                    # mode='eval' ist wichtig, um einen einzelnen Ausdruck zu parsen.
                    parsed_expr = ast.parse(original_value, mode='eval')
                    return parsed_expr.body
                except SyntaxError:
                    # Fallback: Wenn das Parsen fehlschlägt, als normalen String behandeln.
                    return ast.Constant(value=original_value)

            # Fall 2: Der ursprüngliche Wert war ein normaler String
            # Dies erkennen wir daran, dass der anonymisierte Name auf '_s' endet.
            # Dies ist eine Heuristik, aber in unserem Fall zuverlässig.
            if node.id.endswith('_s'):
                 return ast.Constant(value=original_value)

            # Fall 3: Es ist ein normaler Bezeichner (Variable, Funktion etc.)
            node.id = original_value
        
        return node

    def visit_Attribute(self, node):
        """Besucht Attributzugriffe (z.B. obj.attribut)."""
        # Zuerst das Objekt selbst de-anonymisieren (z.B. t_12_v -> result)
        self.visit(node.value)
        
        # Dann das Attribut de-anonymisieren (z.B. t_1_v -> value)
        if node.attr in self.reverse_mapping:
            node.attr = self.reverse_mapping[node.attr]
            
        return node
        
    def visit_FunctionDef(self, node):
        """Besucht Funktions- und Methodendefinitionen."""
        if node.name in self.reverse_mapping:
            node.name = self.reverse_mapping[node.name]
        self.generic_visit(node)
        return node

    def visit_ClassDef(self, node):
        """Besucht Klassendefinitionen."""
        if node.name in self.reverse_mapping:
            node.name = self.reverse_mapping[node.name]
        self.generic_visit(node)
        return node

    def visit_arg(self, node):
        """Besucht Funktions- und Methodenparameter."""
        if node.arg in self.reverse_mapping:
            node.arg = self.reverse_mapping[node.arg]
        self.generic_visit(node)
        return node

    def visit_alias(self, node):
        """Besucht Import-Aliase."""
        if node.asname in self.reverse_mapping:
            node.asname = self.reverse_mapping[node.asname]
        return node

def main():
    """Hauptfunktion zum Laden, Rekonstruieren und Speichern."""
    parser = argparse.ArgumentParser(
        description="Rekonstruiert ein anonymisiertes Python-Skript mithilfe einer Mapping-Datei."
    )
    parser.add_argument("anonymized_file", help="Der Pfad zum anonymisierten Python-Skript.")
    parser.add_argument("mapping_file", help="Der Pfad zur mapping.json-Datei.")
    args = parser.parse_args()

    # Lade die Mapping-Datei
    try:
        with open(args.mapping_file, 'r', encoding='utf-8') as f:
            mapping = json.load(f)
    except FileNotFoundError:
        print(f"Fehler: Die Mapping-Datei '{args.mapping_file}' wurde nicht gefunden.", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError:
        print(f"Fehler: Die Datei '{args.mapping_file}' ist keine gültige JSON-Datei.", file=sys.stderr)
        sys.exit(1)

    # Lade den anonymisierten Code
    try:
        with open(args.anonymized_file, 'r', encoding='utf-8') as f:
            anonymized_code = f.read()
    except FileNotFoundError:
        print(f"Fehler: Die anonymisierte Datei '{args.anonymized_file}' wurde nicht gefunden.", file=sys.stderr)
        sys.exit(1)

    # Parse den anonymisierten Code in einen AST
    try:
        tree = ast.parse(anonymized_code)
    except SyntaxError as e:
        print(f"Fehler: Die anonymisierte Datei enthält einen Syntaxfehler: {e}", file=sys.stderr)
        sys.exit(1)

    # Transformiere den AST zurück zum Originalzustand
    deanonymizer = DeAnonymizer(mapping)
    reconstructed_tree = deanonymizer.visit(tree)
    ast.fix_missing_locations(reconstructed_tree)

    # Wandle den rekonstruierten AST zurück in Code um
    reconstructed_code = ast.unparse(reconstructed_tree)

    # Speichere den rekonstruierten Code
    output_filename = "reconstructed_code.py"
    try:
        with open(output_filename, 'w', encoding='utf-8') as f:
            f.write(reconstructed_code)
        
        print("Rekonstruktion erfolgreich abgeschlossen.")
        print(f"-> Der wiederhergestellte Code wurde in '{output_filename}' gespeichert.")
        
    except Exception as e:
        print(f"Fehler beim Schreiben der Ausgabedatei: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
