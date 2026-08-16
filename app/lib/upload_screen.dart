// Teacher uploads a lesson and asks the LLM (or the rule-based baseline) to
// generate questions from it. This screen only ever produces PENDING
// questions - the hand-off button at the end goes straight to the approval
// screen, because nothing generated here is allowed near a child yet.

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import 'api.dart' as api;

class UploadScreen extends StatefulWidget {
  /// Called when the teacher taps "Review Now" after generating - lets the
  /// hosting TeacherDashboard switch to the Approve tab instead of pushing a
  /// new route (this screen has no Scaffold/AppBar of its own any more; the
  /// dashboard owns both).
  final VoidCallback? onReviewNow;

  const UploadScreen({super.key, this.onReviewNow});

  @override
  State<UploadScreen> createState() => _UploadScreenState();
}

class _UploadScreenState extends State<UploadScreen> {
  final TextEditingController _titleController = TextEditingController();
  String _subject = 'safety';
  String _method = 'llm';
  int _perTopic = 4;
  PlatformFile? _pickedFile;

  bool _busy = false;
  String? _error;
  Map<String, dynamic>? _lessonResult;
  Map<String, dynamic>? _generateResult;

  @override
  void dispose() {
    _titleController.dispose();
    super.dispose();
  }

  Future<void> _pickFile() async {
    final result = await FilePicker.pickFiles(
      withData: true, // load bytes into memory directly - needed for Flutter web, harmless on mobile
      type: FileType.custom,
      allowedExtensions: ['txt', 'pdf'],
    );
    if (result != null && result.files.isNotEmpty) {
      setState(() => _pickedFile = result.files.single);
    }
  }

  Future<void> _upload() async {
    final title = _titleController.text.trim();
    if (title.isEmpty || _pickedFile == null || _pickedFile!.bytes == null) {
      setState(() => _error = 'Pick a title and a file first.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _lessonResult = null;
      _generateResult = null;
    });
    try {
      final lesson = await api.uploadLesson(
        title: title,
        subject: _subject,
        fileBytes: _pickedFile!.bytes!,
        filename: _pickedFile!.name,
      );
      setState(() => _lessonResult = lesson);
    } catch (e) {
      setState(() => _error = 'Upload failed: $e');
    } finally {
      setState(() => _busy = false);
    }
  }

  Future<void> _generate() async {
    final lessonId = _lessonResult?['lesson_id'] as int?;
    if (lessonId == null) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await api.generateQuestions(lessonId, perTopic: _perTopic, method: _method);
      setState(() => _generateResult = result);
    } catch (e) {
      setState(() => _error = 'Generation failed: $e');
    } finally {
      setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 480),
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
                TextField(
                  controller: _titleController,
                  decoration: const InputDecoration(labelText: 'Lesson title'),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: _subject,
                  decoration: const InputDecoration(labelText: 'Subject'),
                  items: const [
                    DropdownMenuItem(value: 'safety', child: Text('Safety')),
                    DropdownMenuItem(value: 'school', child: Text('School')),
                  ],
                  onChanged: (v) => setState(() => _subject = v ?? 'safety'),
                ),
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  icon: const Icon(Icons.attach_file),
                  label: Text(_pickedFile?.name ?? 'Choose a .txt or .pdf file'),
                  onPressed: _busy ? null : _pickFile,
                ),
                const SizedBox(height: 16),
                FilledButton(
                  onPressed: (_busy || _pickedFile == null) ? null : _upload,
                  child: const Text('Upload Lesson'),
                ),
                if (_lessonResult != null) ...[
                  const Divider(height: 32),
                  Text(
                    'Uploaded: ${_lessonResult!['topics_created']} topic(s) found.',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 12),
                  Row(children: [
                    Expanded(
                      child: DropdownButtonFormField<String>(
                        initialValue: _method,
                        decoration: const InputDecoration(labelText: 'Generator'),
                        items: const [
                          DropdownMenuItem(value: 'llm', child: Text('LLM (Llama 3.2)')),
                          DropdownMenuItem(value: 'rule', child: Text('Rule-based baseline')),
                        ],
                        onChanged: (v) => setState(() => _method = v ?? 'llm'),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: DropdownButtonFormField<int>(
                        initialValue: _perTopic,
                        decoration: const InputDecoration(labelText: 'Questions/topic'),
                        items: [2, 3, 4, 5]
                            .map((n) => DropdownMenuItem(value: n, child: Text('$n')))
                            .toList(),
                        onChanged: (v) => setState(() => _perTopic = v ?? 4),
                      ),
                    ),
                  ]),
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: _busy ? null : _generate,
                    child: const Text('Generate Questions'),
                  ),
                ],
                if (_generateResult != null) ...[
                  const Divider(height: 32),
                  Text(
                    'Generated ${_generateResult!['questions_generated']} question(s) across '
                    '${_generateResult!['topics_processed']} topic(s). All pending - nothing '
                    'reaches a child until they are reviewed.',
                    style: Theme.of(context).textTheme.bodyMedium,
                  ),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    icon: const Icon(Icons.fact_check),
                    label: const Text('Review Now'),
                    onPressed: widget.onReviewNow,
                  ),
                ],
                if (_busy) const Padding(
                  padding: EdgeInsets.only(top: 16),
                  child: Center(child: CircularProgressIndicator()),
                ),
                if (_error != null) Padding(
                  padding: const EdgeInsets.only(top: 16),
                  child: Text(_error!, style: const TextStyle(color: Colors.red)),
                ),
              ],
            ),
          ),
        ),
    );
  }
}
