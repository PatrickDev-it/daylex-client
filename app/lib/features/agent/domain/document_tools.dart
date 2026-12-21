import 'dart:async';
import 'dart:convert';

import '../../../l10n/app_localizations.dart';
import '../../../l10n/labels.dart';
import '../../document/export/document_export.dart';
import '../../document/model/document.dart';
import '../../document/model/document_review.dart';
import '../../document/model/operations.dart';
import '../../document/render/page_fit.dart';
import '../../document/service/document_service.dart';
import 'agent_protocol.dart';

part 'tool_specs.g.dart';

/// JSON-schema description of a tool, as the server's registry declares it.
class ToolSpec {
  const ToolSpec(
    this.name,
    this.description,
    this.parameters, {
    this.requiresApproval = false,
    this.mutates = true,
  });

  final String name;
  final String description;
  final Map<String, dynamic> parameters;

  /// Destructive tools wait for the user to approve them in the chat.
  final bool requiresApproval;

  /// Whether the tool changes the document (and so shows up in Review).
  final bool mutates;

  factory ToolSpec.fromJson(Map<String, dynamic> json) => ToolSpec(
    json['name'] as String,
    json['description'] as String,
    (json['parameters'] as Map).cast<String, dynamic>(),
    requiresApproval: json['requiresApproval'] as bool,
    mutates: json['mutates'] as bool,
  );

  Map<String, dynamic> toJson() => {
    'name': name,
    'description': description,
    'parameters': parameters,
    'requiresApproval': requiresApproval,
    'mutates': mutates,
  };
}

ToolSpec? toolSpec(String name) =>
    appToolSpecs.where((t) => t.name == name).firstOrNull;

/// The tools the agent can call. Declared once, in the server's registry
/// (daylex_server/tools.py), and generated into tool_specs.g.dart: a tool
/// is never added or changed here.
final appToolSpecs = [
  for (final spec in jsonDecode(_toolsJson) as List)
    ToolSpec.fromJson((spec as Map).cast<String, dynamic>()),
];

/// The fields of a block's style and of the page (rfc/055), each with its
/// schema, as the server's registry declares them; a margin is
/// `margins.<side>`. The tools name them in prose: declared as properties,
/// they would fix the order the model can write them in.
final Map<String, Map<String, dynamic>> styleFieldSpecs = {
  for (final MapEntry(:key, :value)
      in (jsonDecode(_styleFieldsJson) as Map).entries)
    key as String: (value as Map).cast<String, dynamic>(),
};

/// What the executor needs from the app. Implemented by the agent controller
/// on top of the workspace state, so tools never reach into widgets.
abstract interface class ToolHost {
  PaperDocument? get activeDocument;

  /// Applies operations to the active document as one undo step.
  void applyOperations(List<DocOperation> ops, {required String label});

  void openNewDocument(PaperDocument doc);

  /// [doc] with every page the PDF cannot hold split into pages it can ([PageFitter]).
  Future<FittedDocument> fitPages(PaperDocument doc);

  /// Saves the active document as a file in [format]. Returns the saved path, or null if the user cancelled.
  Future<String?> exportActiveDocument({ExportFormat format = ExportFormat.pdf});

  AgentAttachment? attachment(String name);

  /// The default style, which a new document starts from (rfc/055).
  DocTheme get defaultTheme;

  /// Makes [theme] the default style.
  void saveDefaultTheme(DocTheme theme);
}

class ToolResult {
  const ToolResult.ok(this.summary, {this.focusPage, this.data}) : ok = true;
  const ToolResult.error(this.summary)
    : ok = false,
      focusPage = null,
      data = null;

  final bool ok;
  final String summary;

  /// 1-based page the preview should show after this call.
  final int? focusPage;
  final Map<String, dynamic>? data;

  /// What the server receives of the call (`POST /v1/agent/runs/{id}/tool-results`).
  Map<String, dynamic> toJson() => {
    'ok': ok,
    'summary': summary,
    'focusPage': ?focusPage,
    'data': ?data,
  };
}

/// The server's grouped transport operation is not another tool offered to the agent.
final agentToolSpecs = appToolSpecs.where((tool) => tool.name != ToolNames.resetBodyStyle);

/// The names of the tools, as the server's registry declares them (see [appToolSpecs]): the one place the
/// app spells them.
abstract final class ToolNames {
  static const createDocument = 'create_document';
  static const readDocument = 'read_document';
  static const addPage = 'add_page';
  static const deletePage = 'delete_page';
  static const updatePage = 'update_page';
  static const replaceText = 'replace_text';
  static const insertBlock = 'insert_block';
  static const updateBlock = 'update_block';
  static const removeBlock = 'remove_block';
  static const addTable = 'add_table';
  static const addImage = 'add_image';
  static const changeLayout = 'change_layout';
  static const setTheme = 'set_theme';
  static const setStyle = 'set_style';
  static const setHeaderFooter = 'set_header_footer';
  static const formatBlock = 'format_block';
  static const resetBodyStyle = 'reset_body_style';
  static const updateMetadata = 'update_metadata';
  static const exportPdf = 'export_pdf';
  static const exportFile = 'export_file';

  static const all = {
    createDocument,
    readDocument,
    addPage,
    deletePage,
    updatePage,
    replaceText,
    insertBlock,
    updateBlock,
    removeBlock,
    addTable,
    addImage,
    changeLayout,
    setTheme,
    setStyle,
    setHeaderFooter,
    formatBlock,
    resetBodyStyle,
    updateMetadata,
    exportPdf,
    exportFile,
  };
}

/// Human label for a running tool call, in the app language.
String describeToolCall(
  AppLocalizations l,
  String name,
  Map<String, dynamic> args,
) {
  final page = args['page'];
  final on = page is num ? l.toolOnPage('$page') : '';
  return switch (name) {
    ToolNames.createDocument => l.toolCreateDocument(
      '${args['title'] ?? l.toolDocumentFallback}',
    ),
    ToolNames.readDocument => l.toolReadDocument,
    ToolNames.addPage => l.toolAddPage,
    ToolNames.deletePage => l.toolDeletePage(on),
    ToolNames.updatePage => l.toolUpdatePage(on),
    ToolNames.replaceText => l.toolReplaceText('${args['find']}'),
    ToolNames.insertBlock => l.toolInsertBlock(on),
    ToolNames.updateBlock => l.toolUpdateBlock('${args['block'] ?? ''}', on),
    ToolNames.removeBlock => l.toolRemoveBlock('${args['block'] ?? ''}', on),
    ToolNames.addTable => l.toolAddTable(on),
    ToolNames.addImage => l.toolAddImage(on),
    ToolNames.changeLayout => l.toolChangeLayout(on),
    ToolNames.setTheme => l.toolSetTheme,
    ToolNames.setStyle => l.toolSetStyle,
    ToolNames.setHeaderFooter => l.toolSetHeaderFooter,
    ToolNames.resetBodyStyle => l.toolSetStyle,
    ToolNames.formatBlock => l.toolFormatBlock('${args['block'] ?? ''}', on),
    ToolNames.updateMetadata => l.toolUpdateMetadata,
    ToolNames.exportPdf || AssistantActions.convertiPdf => l.toolExportPdf,
    ToolNames.exportFile => l.toolExportFile(
      switch (exportFileFormats[args['format']]) {
        final format? => l.exportFormatLabel(format),
        null => '${args['format']}',
      },
    ),
    AssistantActions.nuovoDocumento => l.toolNewDocument,
    AssistantActions.mostra => switch ((args['area'], args['visibile'] == true)) {
      (AssistantActions.areaConversazioni, true) => l.toolShowList,
      (AssistantActions.areaConversazioni, false) => l.toolHideList,
      (_, true) => l.toolShowPanel,
      (_, false) => l.toolHidePanel,
    },
    AssistantActions.apriBrowser => l.toolOpenBrowser,
    AssistantActions.vaiAPagina => l.toolGoToPage('${args['pagina']}'),
    _ => l.operationRunning,
  };
}

/// Validates tool arguments and turns them into [DocOperation]s.
class DocumentToolExecutor {
  DocumentToolExecutor(this.host, {this.service = const DocumentService()});

  final ToolHost host;
  final DocumentService service;

  /// One handler per tool of the server's registry; [handledTools] is what a guard test compares to it.
  late final Map<String, FutureOr<ToolResult> Function(_Run)> _handlers = {
    ToolNames.readDocument: _read,
    ToolNames.addPage: _addPage,
    ToolNames.deletePage: _deletePage,
    ToolNames.updatePage: _updatePage,
    ToolNames.replaceText: _replaceText,
    ToolNames.insertBlock: _insertBlock,
    ToolNames.updateBlock: _updateBlock,
    ToolNames.removeBlock: _removeBlock,
    ToolNames.addTable: _addTable,
    ToolNames.addImage: _addImage,
    ToolNames.changeLayout: _changeLayout,
    ToolNames.setTheme: _setTheme,
    ToolNames.setStyle: _setStyle,
    ToolNames.setHeaderFooter: _setHeaderFooter,
    ToolNames.formatBlock: _formatBlock,
    ToolNames.resetBodyStyle: _resetBodyStyle,
    ToolNames.updateMetadata: _updateMetadata,
    ToolNames.exportPdf: _exportPdf,
    ToolNames.exportFile: _exportFile,
  };

  /// The tools it runs on the open document, besides [ToolNames.createDocument] which opens one.
  Set<String> get handledTools => {ToolNames.createDocument, ..._handlers.keys};

  Future<ToolResult> execute(AgentToolCall call) async {
    try {
      return await _execute(call.name, call.arguments);
    } on DocumentOperationException catch (e) {
      return ToolResult.error(e.message);
    } on _ArgumentError catch (e) {
      return ToolResult.error(e.message);
    } on StyleException catch (e) {
      return ToolResult.error(e.message);
    } on ExportStopped catch (e) {
      return ToolResult.error(e.stop.told);
    } catch (e) {
      // Arguments of the wrong type (a string where a list is due) throw a TypeError, not an
      // _ArgumentError: still the model's mistake, told back to it so it can retry.
      return ToolResult.error('Argomenti non validi: $e');
    }
  }

  Future<ToolResult> _execute(String name, Map<String, dynamic> a) async {
    if (name == ToolNames.createDocument) return _create(a);

    final doc = host.activeDocument;
    if (doc == null) {
      return const ToolResult.error('Nessun documento aperto.');
    }
    final handler = _handlers[name];
    if (handler == null) {
      return ToolResult.error('Strumento sconosciuto "$name".');
    }
    return handler(_Run(host, doc, a, service));
  }

  ToolResult _read(_Run r) =>
      ToolResult.ok('Lette ${r.doc.pages.length} pagine', data: r.doc.toJson());

  Future<ToolResult> _addPage(_Run r) async {
    final page = DocPage.fromJson(_pageJson(r.args['page']));
    final at = r.position() ?? r.doc.pages.length;
    return r.apply(
      [AddPage(page, index: at)],
      'Aggiunta la pagina ${at + 1}',
      focus: at + 1,
    );
  }

  Future<ToolResult> _deletePage(_Run r) async {
    final i = r.pageIndex();
    // Show the page that preceded the deleted one.
    return r.apply(
      [DeletePage(i)],
      'Eliminata la pagina ${i + 1}',
      focus: i == 0 ? 1 : i,
    );
  }

  Future<ToolResult> _updatePage(_Run r) async {
    final a = r.args;
    final i = r.pageIndex();
    return r.apply(
      [
        UpdatePage(
          i,
          title: a['title'] as String?,
          layout: a['layout'] == null ? null : PageLayout.parse(a['layout']),
          blocks: a['blocks'] == null ? null : _blocks(a['blocks']),
        ),
      ],
      'Aggiornata la pagina ${i + 1}',
      focus: i + 1,
    );
  }

  Future<ToolResult> _replaceText(_Run r) async {
    final a = r.args;
    final find = a['find'] as String? ?? '';
    final i = a['page'] == null ? null : r.pageIndex();
    final count = service.countOccurrences(r.doc, find, pageIndex: i);
    if (count == 0) return ToolResult.error(_notFound(r.doc, find, i));
    final replace = a['replace'] as String? ?? '';
    final done = await r.apply(
      [ReplaceText(find, replace, pageIndex: i)],
      count == 1 ? 'Sostituita 1 occorrenza' : 'Sostituite $count occorrenze',
      focus: i == null ? null : i + 1,
    );
    // Tell the agent what a rename or anonymisation missed: the same text
    // on other pages, or a name from it in another form ("Rossi").
    final left = _leftovers(host.activeDocument!, find, replace);
    return left.isEmpty
        ? done
        : ToolResult.ok(
            '${done.summary}. Ancora nel documento: $left. '
            'Se è lo stesso nome o testo, sostituisci anche questo.',
            focusPage: done.focusPage,
          );
  }

  Future<ToolResult> _insertBlock(_Run r) async {
    final i = r.pageIndex();
    final block = DocBlock.fromJson(_blockJson(r.args['block']));
    return r.apply(
      [InsertBlock(i, block, index: r.position())],
      'Inserito un blocco a pagina ${i + 1}',
      focus: i + 1,
    );
  }

  Future<ToolResult> _updateBlock(_Run r) async {
    final (i, b, current) = _locateBlock(r);
    final content = _blockJson(r.args['content']);
    // New content keeps the block's look unless it says otherwise.
    final block = DocBlock.fromJson({
      if (!current.style.isEmpty) 'style': current.style.toJson(),
      ...content,
      'id': current.id,
    });
    return r.apply(
      [UpdateBlock(block)],
      'Aggiornato il blocco ${b + 1} a pagina ${i + 1}',
      focus: i + 1,
    );
  }

  Future<ToolResult> _removeBlock(_Run r) async {
    final (i, b, current) = _locateBlock(r);
    return r.apply(
      [RemoveBlock(current.id)],
      'Rimosso il blocco ${b + 1} da pagina ${i + 1}',
      focus: i + 1,
    );
  }

  /// The 0-based page and block that [r] names, and the block.
  (int, int, DocBlock) _locateBlock(_Run r) {
    // In a one-page letter the page is not in doubt: models sometimes
    // repeat the block number there ("page": 5, "block": 5).
    final i = r.doc.pages.length == 1 ? 0 : r.pageIndex();
    final blocks = r.doc.pages[i].blocks;
    final number = r.args['block'];
    if (number is! num) throw _ArgumentError('Manca "block".');
    final b = number.toInt() - 1;
    if (b < 0 || b >= blocks.length) {
      throw _ArgumentError(
        'Il blocco ${number.toInt()} non esiste a pagina ${i + 1} '
        '(${blocks.length} blocchi).',
      );
    }
    return (i, b, blocks[b]);
  }

  Future<ToolResult> _addTable(_Run r) async {
    final i = r.pageIndex();
    final columns = [
      for (final c in r.args['columns'] as List? ?? const []) '$c',
    ];
    final twin = r.doc.pages[i].blocks.indexWhere(
      (b) => b is TableBlock && b.columns.join('|') == columns.join('|'),
    );
    if (twin >= 0) {
      throw _ArgumentError(
        'La pagina ${i + 1} ha già questa tabella (blocco ${twin + 1}). Per aggiungere '
        'righe chiama ${ToolNames.updateBlock} sul blocco ${twin + 1} con tutte le righe.',
      );
    }
    final block = DocBlock.fromJson({
      ...r.args,
      'type': 'table',
      'id': newId(),
    });
    return r.apply(
      [InsertBlock(i, block, index: r.position())],
      'Aggiunta una tabella a pagina ${i + 1}',
      focus: i + 1,
    );
  }

  Future<ToolResult> _addImage(_Run r) async {
    final a = r.args;
    final i = r.pageIndex();
    final attachment = a['attachment'] as String?;
    final file = attachment == null ? null : host.attachment(attachment);
    if (attachment != null && file == null) {
      throw _ArgumentError('Allegato "$attachment" non trovato.');
    }
    final block = ImageBlock(
      id: newId(),
      bytes: file?.bytes,
      caption: a['caption'] as String? ?? '',
      height: (a['height'] as num?)?.toDouble() ?? 200,
    );
    return r.apply(
      [InsertBlock(i, block, index: r.position())],
      "Aggiunta un'immagine a pagina ${i + 1}",
      focus: i + 1,
    );
  }

  Future<ToolResult> _changeLayout(_Run r) async {
    final i = r.pageIndex();
    final layout = PageLayout.parse(r.args['layout']);
    return r.apply(
      [UpdatePage(i, layout: layout)],
      'Impaginazione aggiornata a pagina ${i + 1}',
      focus: i + 1,
    );
  }

  Future<ToolResult> _setTheme(_Run r) async {
    final a = r.args;
    final accent = parseColor(a['accent']);
    if (a['accent'] != null && accent == null) {
      throw _ArgumentError('Colore non valido "${a['accent']}".');
    }
    return r.apply([
      SetTheme(
        r.doc.theme.copyWith(
          accent: accent,
          brandName: a['brandName'] as String?,
        ),
      ),
    ], 'Tema aggiornato');
  }

  Future<ToolResult> _setStyle(_Run r) async {
    final done = await r.apply(
      [SetTheme(r.doc.theme.patchStyle(r.args))],
      'Stile aggiornato',
      keepPages: true,
    );
    return _savedAsDefault(r, done);
  }

  Future<ToolResult> _setHeaderFooter(_Run r) async {
    final a = r.args;
    final slot =
        RegionSlot.parse(a['region']) ??
        (throw _ArgumentError('Manca "region": uno tra ${RegionSlot.values.map((s) => s.name).join(', ')}.'));
    final PageRegion? region;
    if (a['reset'] == true) {
      region = null;
    } else if (a['remove'] == true) {
      region = const PageRegion();
    } else {
      final shown = DocStyles(r.doc.theme).region(slot);
      // A first page set for the first time starts blank, in the style of the other pages.
      final current =
          r.doc.theme.regions[slot] ?? (slot.isFirst ? PageRegion(style: shown.style, line: shown.line) : shown);
      final patched = current.patch(a);
      region = a.containsKey('logo') ? patched.withLogo(a['logo'] == null ? null : _logo(a['logo'])) : patched;
    }
    final done = await r.apply([SetTheme(r.doc.theme.withRegion(slot, region))], switch (slot) {
      RegionSlot.header => 'Intestazione aggiornata',
      RegionSlot.footer => 'Piè di pagina aggiornato',
      RegionSlot.firstHeader => 'Intestazione della prima pagina aggiornata',
      RegionSlot.firstFooter => 'Piè di pagina della prima pagina aggiornato',
    });
    return _savedAsDefault(r, done);
  }

  /// The logo `set_header_footer` names: an attachment of the chat, its height in points and its side.
  RegionLogo _logo(Object? value) {
    final a = _map(value);
    final name = a['attachment'];
    final file = name is String ? host.attachment(name) : null;
    if (file == null) throw _ArgumentError('Allegato "${name ?? ''}" non trovato.');
    final height = a['height'] ?? 40;
    if (height is! num || height < 8 || height > 200) {
      throw const StyleException('Stile non valido: "height" deve essere un numero da 8 a 200.');
    }
    final align = a['align'] ?? 'left';
    if (align != 'left' && align != 'center' && align != 'right') {
      throw const StyleException('Stile non valido: "align" deve essere uno tra left, center, right.');
    }
    return RegionLogo(
      bytes: file.bytes,
      height: height.toDouble(),
      align: BlockAlign.values.byName(align as String),
    );
  }

  Future<ToolResult> _resetBodyStyle(_Run r) async {
    final ids = r.args['targets'];
    final limits = toolSpec(ToolNames.resetBodyStyle)!.parameters['properties']['targets'];
    if (r.args.length != 3 ||
        r.args['documentId'] != r.doc.id ||
        r.args['revision'] != r.doc.metadata.updatedAt.toIso8601String() ||
        ids is! List || ids.isEmpty || ids.length > (limits['maxItems'] as int) ||
        ids.any((id) => id is! String || id.trim().isEmpty || id.length > (limits['items']['maxLength'] as int))) {
      return const ToolResult.error('Documento cambiato o selezione non valida. Nessuna modifica applicata.');
    }
    final targets = ids.toSet();
    final seen = <String>{};
    final ops = <DocOperation>[];
    for (final page in r.doc.pages) {
      for (final block in page.blocks) {
        if (!seen.add(block.id)) return const ToolResult.error('Identificatore di blocco duplicato.');
        if (block is! ParagraphBlock) continue;
        final fields = block.style.toJson();
        final reset = {for (final key in _bodyFields) if (fields.containsKey(key)) key: null};
        if (reset.isEmpty) continue;
        if (!targets.remove(block.id)) return const ToolResult.error('I paragrafi sono cambiati.');
        ops.add(UpdateBlock(block.withStyle(block.style.patch(reset))));
      }
    }
    if (targets.isNotEmpty || ops.length != ids.length) {
      return const ToolResult.error('I paragrafi non corrispondono alla richiesta.');
    }
    return r.apply(ops, 'Stile ripristinato su ${ops.length} paragrafi', keepPages: true);
  }

  Future<ToolResult> _formatBlock(_Run r) async {
    final (i, b, current) = _locateBlock(r);
    final style = r.args['style'] == null ? BlockStyle.empty : current.style.patch(r.args['style']);
    return r.apply(
      [UpdateBlock(current.withStyle(style))],
      'Formattato il blocco ${b + 1} a pagina ${i + 1}',
      keepPages: true,
      focus: i + 1,
    );
  }

  /// [done], and the document's style saved as the default when the call asks (`saveAsDefault`).
  ToolResult _savedAsDefault(_Run r, ToolResult done) {
    if (r.args['saveAsDefault'] != true) return done;
    host.saveDefaultTheme(host.activeDocument!.theme);
    return ToolResult.ok(
      '${done.summary}. Salvato come stile predefinito: i nuovi documenti partiranno da qui',
      focusPage: done.focusPage,
    );
  }

  Future<ToolResult> _updateMetadata(_Run r) async {
    final a = r.args;
    return r.apply([
      UpdateMetadata(
        title: a['title'] as String?,
        subtitle: a['subtitle'] as String?,
        client: a['client'] as String?,
        author: a['author'] as String?,
        status: DocumentStatus.values
            .where((s) => s.name == a['status'])
            .firstOrNull,
      ),
    ], 'Dati aggiornati');
  }

  Future<ToolResult> _exportPdf(_Run r) async =>
      _saved(await host.exportActiveDocument());

  Future<ToolResult> _exportFile(_Run r) async {
    final format = exportFileFormats[r.args['format']];
    if (format == null) {
      throw _ArgumentError('Formato "${r.args['format']}" non supportato.');
    }
    return _saved(await host.exportActiveDocument(format: format));
  }

  static ToolResult _saved(String? path) => path == null
      ? const ToolResult.error('Esportazione annullata.')
      : ToolResult.ok('Salvato in $path', data: {'path': path});

  Future<ToolResult> _create(Map<String, dynamic> a) async {
    final title = (a['title'] as String?)?.trim();
    if (title == null || title.isEmpty) {
      throw _ArgumentError('Manca il titolo.');
    }
    final pages = (a['pages'] as List? ?? const [])
        .map((p) => DocPage.fromJson(_pageJson(p)))
        .toList();
    if (pages.isEmpty) {
      throw _ArgumentError(DocumentOperationException.lastPageMessage);
    }
    final now = DateTime.now();
    final current = host.activeDocument;
    final doc = PaperDocument(
      id: newId(),
      projectId: current?.projectId ?? '',
      metadata: DocMetadata(
        title: title,
        subtitle: a['subtitle'] as String? ?? '',
        client: a['client'] as String? ?? '',
        author: a['author'] as String? ?? '',
        createdAt: now,
        updatedAt: now,
      ),
      theme: host.defaultTheme.copyWith(
        accent: parseColor(a['accent']),
        brandName: a['brandName'] as String?,
      ),
      pages: pages,
    );
    final fit = await host.fitPages(doc);
    if (fit.overflowing.isNotEmpty) throw _ArgumentError(_tooLarge(fit));
    host.openNewDocument(fit.document);
    final count = fit.document.pages.length;
    return ToolResult.ok(
      fitSummary(
        count == 1
            ? 'Creato un documento di 1 pagina'
            : 'Creato un documento di $count pagine',
        fit,
      ),
      focusPage: 1,
      data: {'documentId': doc.id},
    );
  }

  static final _name = RegExp(r'[A-ZÀ-Ý][A-Za-zÀ-ÿ]{3,}');

  /// A not-found error that says where the text actually is, so a wrong
  /// page guess is fixed on the next step instead of retried blindly.
  String _notFound(PaperDocument doc, String find, int? pageIndex) {
    if (pageIndex == null || service.countOccurrences(doc, find) == 0) {
      return '"$find" non trovato.';
    }
    final pages = [
      for (var p = 0; p < doc.pages.length; p++)
        if (service.countOccurrences(doc, find, pageIndex: p) > 0) p + 1,
    ];
    final where = pages.isEmpty
        ? 'solo nel titolo, nel sottotitolo o nel cliente del documento, o in intestazione e piè di pagina'
        : 'a pagina ${pages.join(', ')}';
    return '"$find" non è a pagina ${pageIndex + 1}: è $where. '
        'Ometti "page" per sostituirlo ovunque.';
  }

  String _leftovers(PaperDocument doc, String find, String replace) {
    final forms = {
      find,
      // Names inside a filled-in placeholder ("[Nome Cognome]") are not names.
      if (!find.contains('['))
        for (final m in _name.allMatches(find)) m[0]!,
    };
    return [
      for (final form in forms)
        if (!replace.contains(form))
          if (service.countOccurrences(doc, form) case final n when n > 0)
            '"$form" ×$n',
    ].join(', ');
  }

  /// What the agent is told of pages split to fit A4: the page numbers it works with have changed.
  static String fitSummary(String summary, FittedDocument fit) {
    if (!fit.changed) return summary;
    final moved = [
      for (final s in fit.splits)
        'il contenuto della pagina ${s.page} supera una pagina A4 ed è stato distribuito sulle pagine '
            '${s.first}-${s.first + s.count - 1}, senza togliere testo',
    ];
    return '$summary. Attenzione: ${moved.join('; ')}. Le pagine sono rinumerate: il documento ora ha '
        '${fit.document.pages.length} pagine. Usa questa numerazione per le prossime modifiche';
  }

  /// Why an edit is refused when a page would not fit and cannot be split.
  static String _tooLarge(FittedDocument fit) =>
      'Modifica non applicata: a pagina ${fit.overflowing.join(', ')} un blocco da solo supera lo spazio di una '
      'pagina A4 e non si può dividere (titolo, immagine, indicatori o testo senza spazi). Accorcialo o '
      'riducine l’altezza e riprova.';

  static Map<String, dynamic> _map(Object? value) {
    if (value is Map) return value.cast<String, dynamic>();
    throw _ArgumentError('Atteso un oggetto, ricevuto ${value.runtimeType}.');
  }

  static List<DocBlock> _blocks(Object? value) => (value as List? ?? const [])
      .map((b) => DocBlock.fromJson(_blockJson(b)))
      .toList();

  /// [value] as a block's JSON, its `style` read as strictly as `format_block` reads one: a saved document drops
  /// what it cannot read, a tool call is told.
  static Map<String, dynamic> _blockJson(Object? value) {
    final json = _map(value);
    if (json['style'] != null) BlockStyle.empty.patch(json['style']);
    return json;
  }

  /// [value] as a page's JSON, each of its blocks read as [_blockJson] reads one (a page skips what is not a block).
  static Map<String, dynamic> _pageJson(Object? value) {
    final json = _map(value);
    for (final b in (json['blocks'] as List? ?? const []).whereType<Map>()) {
      _blockJson(b);
    }
    return json;
  }
}

/// One tool call on the open document: the arguments to read and the one way to apply a change.
class _Run {
  _Run(this.host, this.doc, this.args, this.service);

  final ToolHost host;
  final PaperDocument doc;
  final Map<String, dynamic> args;
  final DocumentService service;

  /// The 0-based index of the page `args[key]` names.
  int pageIndex([String key = 'page']) {
    final value = args[key];
    if (value is! num) throw _ArgumentError('Manca "$key".');
    final index = value.toInt() - 1;
    if (index < 0 || index >= doc.pages.length) {
      throw _ArgumentError(
        'La pagina ${value.toInt()} non esiste (${doc.pages.length} pagine). "$key" è un numero di pagina; i blocchi di una pagina si numerano a parte con "block".',
      );
    }
    return index;
  }

  /// The 0-based index of `args['position']`, if given.
  int? position() {
    final value = args['position'];
    return value is num ? value.toInt() - 1 : null;
  }

  /// Applies [ops] together with the page splits they make necessary, as one undo step: no edit leaves a page
  /// the PDF cannot hold.
  Future<ToolResult> apply(
    List<DocOperation> ops,
    String summary, {
    int? focus,
    bool keepPages = false,
  }) async {
    final fit = await host.fitPages(service.applyAll(doc, ops));
    if (fit.overflowing.isNotEmpty) {
      throw _ArgumentError(DocumentToolExecutor._tooLarge(fit));
    }
    // A style change must not renumber the targets of the next block edits.
    if (keepPages && fit.changed) {
      throw _ArgumentError(
        'Stile non applicato. La pagina ${fit.splits.first.page} supererebbe il formato A4. '
        'Conserva il testo e le pagine. Chiedi se adattare lo stile o modificare la paginazione.',
      );
    }
    if (!identical(host.activeDocument, doc)) {
      throw _ArgumentError(
        'Il documento è cambiato durante la modifica. Nessuna modifica applicata: rileggilo e riprova.',
      );
    }
    host.applyOperations([...ops, ...fit.operations], label: summary);
    return ToolResult.ok(
      DocumentToolExecutor.fitSummary(summary, fit),
      focusPage: focus,
    );
  }
}

class _ArgumentError implements Exception {
  _ArgumentError(this.message);
  final String message;
}
