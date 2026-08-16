// Teacher-facing progress view. A plain table is enough here - the report
// itself IS the interesting part (retention, revision due, transfer gap),
// not how it's drawn, so no charts (see BUILD_GUIDE: "do not spend time on
// charts"). Two modes: one student at a time, with a place for the teacher
// to leave notes, or every student at once grouped by subject.

import 'package:flutter/material.dart';

import 'api.dart' as api;

class ReportScreen extends StatefulWidget {
  const ReportScreen({super.key});

  @override
  State<ReportScreen> createState() => _ReportScreenState();
}

class _ReportScreenState extends State<ReportScreen> {
  bool _showAllStudents = false;

  List<dynamic> _children = [];
  int? _selectedChildId;
  List<dynamic> _report = [];
  List<dynamic> _allReports = [];
  List<dynamic> _daily = [];
  List<dynamic> _comments = [];
  bool _loadingChildren = true;
  bool _loadingReport = false;
  bool _postingComment = false;
  String? _error;

  final TextEditingController _commentController = TextEditingController();

  @override
  void initState() {
    super.initState();
    _loadChildren();
  }

  @override
  void dispose() {
    _commentController.dispose();
    super.dispose();
  }

  Future<void> _loadChildren() async {
    setState(() => _loadingChildren = true);
    try {
      final children = await api.listChildren();
      setState(() {
        _children = children;
        _loadingChildren = false;
      });
      if (_showAllStudents) {
        _loadAllReports();
      } else if (children.isNotEmpty) {
        _selectChild(children.first['id'] as int);
      }
    } catch (e) {
      setState(() {
        _error = 'Could not reach the backend: $e';
        _loadingChildren = false;
      });
    }
  }

  Future<void> _selectChild(int childId) async {
    setState(() {
      _selectedChildId = childId;
      _loadingReport = true;
      _comments = [];
    });
    try {
      final results = await Future.wait([
        api.getReport(childId),
        api.getComments(childId),
        api.getDailyReport(childId),
      ]);
      setState(() {
        _report = results[0];
        _comments = results[1];
        _daily = results[2];
        _loadingReport = false;
      });
    } catch (e) {
      setState(() {
        _error = 'Could not load report: $e';
        _loadingReport = false;
      });
    }
  }

  Future<void> _submitComment() async {
    final text = _commentController.text.trim();
    if (text.isEmpty || _selectedChildId == null) return;
    setState(() => _postingComment = true);
    try {
      await api.addComment(_selectedChildId!, text);
      _commentController.clear();
      final comments = await api.getComments(_selectedChildId!);
      setState(() => _comments = comments);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not save note: $e')));
      }
    } finally {
      if (mounted) setState(() => _postingComment = false);
    }
  }

  Future<void> _loadAllReports() async {
    setState(() => _loadingReport = true);
    try {
      final reports = await api.getAllReports();
      setState(() {
        _allReports = reports;
        _loadingReport = false;
      });
    } catch (e) {
      setState(() {
        _error = 'Could not load class report: $e';
        _loadingReport = false;
      });
    }
  }

  void _setMode(bool allStudents) {
    setState(() {
      _showAllStudents = allStudents;
      _error = null;
    });
    if (allStudents) {
      _loadAllReports();
    } else if (_selectedChildId != null) {
      _selectChild(_selectedChildId!);
    }
  }

  String _fmtPct(dynamic value) => value == null ? '-' : '${((value as num) * 100).toStringAsFixed(0)}%';

  String _fmtTimestamp(String iso) {
    // created_at comes back as "YYYY-MM-DD HH:MM:SS" (SQLite's datetime('now'));
    // a short human date is all a teacher's note needs, not full precision
    final parts = iso.split(' ');
    return parts.isNotEmpty ? parts[0] : iso;
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
          child: Row(
            children: [
              SegmentedButton<bool>(
                segments: const [
                  ButtonSegment(value: false, label: Text('One student'), icon: Icon(Icons.person)),
                  ButtonSegment(value: true, label: Text('All students'), icon: Icon(Icons.groups)),
                ],
                selected: {_showAllStudents},
                onSelectionChanged: (selection) => _setMode(selection.first),
              ),
              const Spacer(),
              IconButton(
                icon: const Icon(Icons.refresh),
                tooltip: 'Refresh',
                onPressed: _showAllStudents ? _loadAllReports : _loadChildren,
              ),
            ],
          ),
        ),
        Expanded(child: _buildBody()),
      ],
    );
  }

  Widget _buildBody() {
    if (_loadingChildren) return const Center(child: CircularProgressIndicator());
    if (_error != null) return Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(_error!)));
    if (_children.isEmpty) return const Center(child: Text('No children yet. Add one from the Student screen first.'));

    if (_showAllStudents) return _buildAllStudentsTable();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          child: DropdownButton<int>(
            value: _selectedChildId,
            items: [
              for (final child in _children)
                DropdownMenuItem(
                  value: child['id'] as int,
                  child: Text('${child['name']} (age ${child['age']})'),
                ),
            ],
            onChanged: (id) {
              if (id != null) _selectChild(id);
            },
          ),
        ),
        Expanded(
          child: _loadingReport
              ? const Center(child: CircularProgressIndicator())
              : ListView(
                  padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                  children: [
                    _buildSingleStudentTable(),
                    const SizedBox(height: 24),
                    _buildDailyProgressTable(),
                    const SizedBox(height: 24),
                    _buildCommentsSection(),
                  ],
                ),
        ),
      ],
    );
  }

  Widget _buildSingleStudentTable() {
    if (_report.isEmpty) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 24),
        child: Text('This child has not answered any questions yet.'),
      );
    }
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: DataTable(
        columns: const [
          DataColumn(label: Text('Topic')),
          DataColumn(label: Text('Known')),
          DataColumn(label: Text('Retention now')),
          DataColumn(label: Text('Revision due?')),
          DataColumn(label: Text('Practice acc.')),
          DataColumn(label: Text('Holdback acc.')),
          DataColumn(label: Text('Transfer gap')),
        ],
        rows: [
          for (final row in _report)
            DataRow(cells: [
              DataCell(Text(row['topic_name'] as String? ?? '-')),
              DataCell(Text(_fmtPct(row['p_known']))),
              DataCell(Text(_fmtPct(row['retention_now']))),
              DataCell(Icon(
                row['revision_due'] == true ? Icons.warning_amber : Icons.check_circle_outline,
                color: row['revision_due'] == true ? Colors.orange : Colors.green,
              )),
              DataCell(Text(_fmtPct(row['practice_accuracy']))),
              DataCell(Text(_fmtPct(row['holdback_accuracy']))),
              DataCell(Text(_fmtPct(row['transfer_gap']))),
            ]),
        ],
      ),
    );
  }

  Widget _buildDailyProgressTable() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              const Icon(Icons.calendar_month_outlined, size: 20, color: Colors.black54),
              const SizedBox(width: 8),
              Text('Daily progress', style: Theme.of(context).textTheme.titleMedium),
            ]),
            const SizedBox(height: 4),
            const Text(
              'Most recent day first, so a trend is readable top to bottom.',
              style: TextStyle(fontSize: 12, color: Colors.black45),
            ),
            const SizedBox(height: 12),
            if (_daily.isEmpty)
              const Text('No answers recorded yet.', style: TextStyle(color: Colors.black54))
            else
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: DataTable(
                  columns: const [
                    DataColumn(label: Text('Date')),
                    DataColumn(label: Text('Questions answered')),
                    DataColumn(label: Text('Correct')),
                    DataColumn(label: Text('Accuracy')),
                  ],
                  rows: [
                    for (final row in _daily)
                      DataRow(cells: [
                        DataCell(Text(row['day'] as String? ?? '-')),
                        DataCell(Text('${row['attempts']}')),
                        DataCell(Text('${row['correct']}')),
                        DataCell(Text(_fmtPct(row['accuracy']))),
                      ]),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildCommentsSection() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              const Icon(Icons.sticky_note_2_outlined, size: 20, color: Colors.black54),
              const SizedBox(width: 8),
              Text('Teacher notes', style: Theme.of(context).textTheme.titleMedium),
            ]),
            const SizedBox(height: 12),
            if (_comments.isEmpty)
              const Text('No notes yet for this student.', style: TextStyle(color: Colors.black54))
            else
              for (final comment in _comments)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Container(
                        margin: const EdgeInsets.only(top: 4),
                        width: 6,
                        height: 6,
                        decoration: const BoxDecoration(color: Color(0xFF1F7A6C), shape: BoxShape.circle),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(comment['text'] as String? ?? ''),
                            const SizedBox(height: 2),
                            Text(
                              _fmtTimestamp(comment['created_at'] as String? ?? ''),
                              style: const TextStyle(fontSize: 11, color: Colors.black45),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _commentController,
                    decoration: const InputDecoration(
                      hintText: 'Add a note about this student’s progress…',
                      isDense: true,
                      border: OutlineInputBorder(),
                    ),
                    onSubmitted: (_) => _submitComment(),
                  ),
                ),
                const SizedBox(width: 8),
                _postingComment
                    ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                    : IconButton.filled(icon: const Icon(Icons.send), onPressed: _submitComment),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildAllStudentsTable() {
    if (_loadingReport) return const Center(child: CircularProgressIndicator());
    if (_allReports.isEmpty) {
      return const Center(child: Text('No student has answered any questions yet.'));
    }

    // group by subject first, then by student, so a teacher scanning for
    // "how is everyone doing on Safety" doesn't have to hunt row by row
    final bySubject = <String, List<dynamic>>{};
    for (final row in _allReports) {
      bySubject.putIfAbsent(row['subject'] as String? ?? 'unknown', () => []).add(row);
    }

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        for (final entry in bySubject.entries) ...[
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Text(
              entry.key[0].toUpperCase() + entry.key.substring(1),
              style: Theme.of(context).textTheme.titleLarge,
            ),
          ),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: DataTable(
              columns: const [
                DataColumn(label: Text('Student')),
                DataColumn(label: Text('Lesson')),
                DataColumn(label: Text('Topic')),
                DataColumn(label: Text('Retention now')),
                DataColumn(label: Text('Revision due?')),
                DataColumn(label: Text('Transfer gap')),
              ],
              rows: [
                for (final row in entry.value)
                  DataRow(cells: [
                    DataCell(Text(row['child_name'] as String? ?? '-')),
                    DataCell(Text(row['lesson_title'] as String? ?? '-')),
                    DataCell(Text(row['topic_name'] as String? ?? '-')),
                    DataCell(Text(_fmtPct(row['retention_now']))),
                    DataCell(Icon(
                      row['revision_due'] == true ? Icons.warning_amber : Icons.check_circle_outline,
                      color: row['revision_due'] == true ? Colors.orange : Colors.green,
                    )),
                    DataCell(Text(_fmtPct(row['transfer_gap']))),
                  ]),
              ],
            ),
          ),
          const SizedBox(height: 16),
        ],
      ],
    );
  }
}
