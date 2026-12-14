/// The language of the documents, as every exported file declares it and writes the few words a file adds of its own.
/// The documents are written in Italian, whatever language the app is shown in: an Italian document exported from an
/// app in English still says `Tabella 1`, and its numbers (`1.234,56`, read by `cell_value.dart`) stay as written.
/// Every writer reads it here, so another document language is a change to this one place.
library;

abstract final class DocLanguage {
  /// BCP 47, as Office, ODF and the HTML `lang` name it.
  static const tag = 'it-IT';
  static const language = 'it';
  static const country = 'IT';

  /// The RTF language id (LCID) of [tag].
  static const rtfLcid = 1040;

  /// The decimal mark of the numbers the documents hold, and the list separator that goes with it: also the CSV
  /// delimiter, as a spreadsheet in this language reads it.
  static const decimalMark = ',';
  static const listSeparator = ';';

  static const untitled = 'Documento senza titolo';
  static const text = 'Testo';
  static const image = 'Immagine';
  static const logo = 'Logo';
  static const metrics = 'Indicatori';
  static const metric = 'Indicatore';
  static const value = 'Valore';
  static const change = 'Variazione';
  static const draft = 'Bozza';
  static const review = 'In revisione';
  static const approved = 'Approvato';

  /// The [n]th table, where it has no heading of its own.
  static String table(int n) => 'Tabella $n';

  /// What a text format writes in an image's place.
  static String imageMarker(String caption) => caption.isEmpty ? '[$image]' : '[$image: $caption]';
}
