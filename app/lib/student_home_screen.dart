// The student's front door: pick who you are (or say hello for the first
// time), pick what to practise, and go. Three short steps, big friendly
// buttons, no reading-heavy forms - built for a 5-8 year old to get through
// with an adult nearby at most, not needing one.

import 'package:flutter/material.dart';

import 'api.dart' as api;
import 'theme.dart';
import 'quiz_screen.dart';

const _kidAccent = AppColors.kidPrimary;
const _avatarColors = [
  Color(0xFF1F7A6C),
  Color(0xFFE07A2B),
  Color(0xFF6B5FA8),
  Color(0xFFC94F6D),
  Color(0xFF3D8FB0),
  Color(0xFF7A9A3F),
];

Color _colorForName(String name) {
  var hash = 0;
  for (final code in name.codeUnits) {
    hash = (hash + code) % _avatarColors.length;
  }
  return _avatarColors[hash];
}

enum _Step { pickStudent, pickLesson, ready }

class StudentHomeScreen extends StatefulWidget {
  const StudentHomeScreen({super.key});

  @override
  State<StudentHomeScreen> createState() => _StudentHomeScreenState();
}

class _StudentHomeScreenState extends State<StudentHomeScreen> {
  _Step _step = _Step.pickStudent;
  bool _loading = true;
  String? _error;

  List<dynamic> _children = [];
  bool _showNewStudentForm = false;
  final _nameController = TextEditingController();
  final _ageController = TextEditingController(text: '6');

  Map<String, dynamic>? _selectedChild;
  List<dynamic> _lessons = [];
  Map<String, dynamic>? _selectedLesson; // null once chosen = "mixed / surprise me"
  bool _mixedChosen = false;

  @override
  void initState() {
    super.initState();
    _loadChildren();
  }

  @override
  void dispose() {
    _nameController.dispose();
    _ageController.dispose();
    super.dispose();
  }

  Future<void> _loadChildren() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final children = await api.listChildren();
      setState(() {
        _children = children;
        _loading = false;
      });
    } catch (e) {
      setState(() {
        _error = 'Could not reach the app. Ask a grown-up for help.';
        _loading = false;
      });
    }
  }

  Future<void> _createStudent() async {
    final name = _nameController.text.trim();
    final age = int.tryParse(_ageController.text.trim()) ?? 6;
    if (name.isEmpty) return;
    setState(() => _loading = true);
    try {
      final child = await api.createChild(name, age);
      await _pickStudent(child);
    } catch (e) {
      setState(() {
        _loading = false;
        _error = 'Could not save your name. Try again!';
      });
    }
  }

  Future<void> _pickStudent(Map<String, dynamic> child) async {
    setState(() {
      _selectedChild = child;
      _loading = true;
      _error = null;
    });
    try {
      final lessons = await api.getLessons();
      setState(() {
        _lessons = lessons;
        _loading = false;
        if (lessons.length >= 2) {
          _step = _Step.pickLesson;
        } else {
          // 0 or 1 subject ready: nothing meaningful to choose between
          _selectedLesson = lessons.isEmpty ? null : lessons.first as Map<String, dynamic>;
          _mixedChosen = lessons.isEmpty;
          _step = _Step.ready;
        }
      });
    } catch (e) {
      setState(() {
        _loading = false;
        _error = 'Could not load subjects. Ask a grown-up for help.';
      });
    }
  }

  void _pickLesson(Map<String, dynamic>? lesson) {
    setState(() {
      _selectedLesson = lesson;
      _mixedChosen = lesson == null;
      _step = _Step.ready;
    });
  }

  void _goBack() {
    setState(() {
      if (_step == _Step.ready && _lessons.length >= 2) {
        _step = _Step.pickLesson;
      } else {
        _step = _Step.pickStudent;
        _selectedChild = null;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    return Theme(
      // a warmer, rounder theme just for the student-facing screens
      data: Theme.of(context).copyWith(
        colorScheme: Theme.of(context).colorScheme.copyWith(primary: _kidAccent),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            backgroundColor: _kidAccent,
            padding: const EdgeInsets.symmetric(vertical: 18, horizontal: 28),
            textStyle: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
          ),
        ),
      ),
      child: Scaffold(
        backgroundColor: const Color(0xFFFBF6EF),
        appBar: AppBar(
          title: Text(switch (_step) {
            _Step.pickStudent => 'Who are you?',
            _Step.pickLesson => 'What do you want to practise?',
            _Step.ready => 'Ready to play?',
          }),
          leading: (_step != _Step.pickStudent || _selectedChild != null)
              ? IconButton(icon: const Icon(Icons.arrow_back), onPressed: _goBack)
              : null,
        ),
        body: SafeArea(child: _buildStep()),
      ),
    );
  }

  Widget _buildStep() {
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_error != null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Text(_error!, textAlign: TextAlign.center, style: const TextStyle(fontSize: 16)),
            const SizedBox(height: 16),
            FilledButton(onPressed: _loadChildren, child: const Text('Try again')),
          ]),
        ),
      );
    }
    return switch (_step) {
      _Step.pickStudent => _buildPickStudent(),
      _Step.pickLesson => _buildPickLesson(),
      _Step.ready => _buildReady(),
    };
  }

  Widget _buildPickStudent() {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 520),
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: _showNewStudentForm || _children.isEmpty
              ? _buildNewStudentForm()
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Wrap(
                      spacing: 16,
                      runSpacing: 16,
                      alignment: WrapAlignment.center,
                      children: [
                        for (final child in _children) _StudentCard(child: child, onTap: () => _pickStudent(child)),
                        _AddStudentCard(onTap: () => setState(() => _showNewStudentForm = true)),
                      ],
                    ),
                  ],
                ),
        ),
      ),
    );
  }

  Widget _buildNewStudentForm() {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Icon(Icons.emoji_emotions_rounded, size: 72, color: _kidAccent),
        const SizedBox(height: 12),
        const Text('What\'s your name?', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
        const SizedBox(height: 20),
        TextField(
          controller: _nameController,
          textCapitalization: TextCapitalization.words,
          style: const TextStyle(fontSize: 18),
          decoration: InputDecoration(
            hintText: 'Your name',
            filled: true,
            fillColor: Colors.white,
            border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _ageController,
          keyboardType: TextInputType.number,
          style: const TextStyle(fontSize: 18),
          decoration: InputDecoration(
            hintText: 'How old are you?',
            filled: true,
            fillColor: Colors.white,
            border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
          ),
        ),
        const SizedBox(height: 24),
        SizedBox(
          width: double.infinity,
          child: FilledButton(onPressed: _createStudent, child: const Text('Let\'s go!')),
        ),
        if (_children.isNotEmpty) ...[
          const SizedBox(height: 8),
          TextButton(
            onPressed: () => setState(() => _showNewStudentForm = false),
            child: const Text('Back to the list'),
          ),
        ],
      ],
    );
  }

  /// Friendly section label for a lesson's created_at date - "Today" and
  /// "Yesterday" read faster than a date for the two cases that come up
  /// most (a teacher approving something right before class), the actual
  /// date otherwise. Lessons already arrive newest-first from the backend,
  /// so grouping preserves that order - this only adds section headers, it
  /// never re-sorts.
  String _dateLabel(String createdAt) {
    final date = DateTime.tryParse(createdAt);
    if (date == null) return 'Earlier';
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final day = DateTime(date.year, date.month, date.day);
    final diff = today.difference(day).inDays;
    if (diff == 0) return 'Today';
    if (diff == 1) return 'Yesterday';
    const months = [
      'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'
    ];
    return '${date.day} ${months[date.month - 1]} ${date.year}';
  }

  Widget _buildPickLesson() {
    // group while preserving the backend's newest-first order, so a student
    // can browse "what's new today" before scrolling into older subjects
    final groups = <String, List<dynamic>>{};
    for (final lesson in _lessons) {
      groups.putIfAbsent(_dateLabel(lesson['created_at'] as String? ?? ''), () => []).add(lesson);
    }

    return Padding(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'Hi ${_selectedChild!['name']}! Pick a subject:',
            style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 20),
          Expanded(
            child: ListView(
              children: [
                for (final entry in groups.entries) ...[
                  Padding(
                    padding: const EdgeInsets.fromLTRB(4, 8, 4, 8),
                    child: Text(
                      entry.key,
                      style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: Colors.black45),
                    ),
                  ),
                  for (final lesson in entry.value)
                    _LessonCard(
                      title: lesson['title'] as String,
                      subject: lesson['subject'] as String,
                      count: lesson['practice_question_count'] as int,
                      onTap: () => _pickLesson(lesson as Map<String, dynamic>),
                    ),
                ],
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 8, 4, 8),
                  child: Text(
                    'Or',
                    style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: Colors.black45),
                  ),
                ),
                _LessonCard(
                  title: 'A bit of everything',
                  subject: 'mixed',
                  count: null,
                  icon: Icons.shuffle_rounded,
                  onTap: () => _pickLesson(null),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildReady() {
    final name = _selectedChild!['name'] as String;
    final subjectLabel = _mixedChosen ? 'a bit of everything' : _selectedLesson?['title'] as String? ?? 'your lesson';
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            CircleAvatar(radius: 56, backgroundColor: _colorForName(name), child: Text(
              name.isNotEmpty ? name[0].toUpperCase() : '?',
              style: const TextStyle(fontSize: 44, color: Colors.white, fontWeight: FontWeight.bold),
            )),
            const SizedBox(height: 20),
            Text('Great, $name!', style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w800)),
            const SizedBox(height: 8),
            Text(
              _lessons.isEmpty
                  ? 'No lessons are ready yet.\nAsk a teacher to add some!'
                  : 'You\'re practising: $subjectLabel',
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 16, color: Colors.black54),
            ),
            const SizedBox(height: 32),
            if (_lessons.isNotEmpty)
              SizedBox(
                width: 220,
                  child: FilledButton.icon(
                  icon: const Icon(Icons.play_arrow_rounded, size: 28),
                  label: const Text("Let's Go!"),
                  onPressed: () => Navigator.of(context).push(
                    MaterialPageRoute(
                      builder: (_) => QuizScreen(
                        childId: _selectedChild!['id'] as int,
                        childName: name,
                        lessonId: _mixedChosen ? null : _selectedLesson!['id'] as int,
                        totalQuestions: _mixedChosen
                            ? _lessons.fold<int>(0, (sum, l) => sum + (l['practice_question_count'] as int))
                            : _selectedLesson!['practice_question_count'] as int,
                      ),
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _StudentCard extends StatelessWidget {
  final Map<String, dynamic> child;
  final VoidCallback onTap;
  const _StudentCard({required this.child, required this.onTap});

  @override
  Widget build(BuildContext context) {
    final name = child['name'] as String;
    return Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(20),
      elevation: 1,
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: onTap,
        child: Container(
          width: 140,
          padding: const EdgeInsets.symmetric(vertical: 22, horizontal: 12),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              CircleAvatar(
                radius: 32,
                backgroundColor: _colorForName(name),
                child: Text(
                  name.isNotEmpty ? name[0].toUpperCase() : '?',
                  style: const TextStyle(fontSize: 26, color: Colors.white, fontWeight: FontWeight.bold),
                ),
              ),
              const SizedBox(height: 10),
              Text(name, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600), textAlign: TextAlign.center),
              Text('age ${child['age']}', style: const TextStyle(fontSize: 12, color: Colors.black45)),
            ],
          ),
        ),
      ),
    );
  }
}

class _AddStudentCard extends StatelessWidget {
  final VoidCallback onTap;
  const _AddStudentCard({required this.onTap});

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(20),
      elevation: 1,
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: onTap,
        child: Container(
          width: 140,
          padding: const EdgeInsets.symmetric(vertical: 22, horizontal: 12),
          child: const Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              CircleAvatar(radius: 32, backgroundColor: Color(0xFFEFEFEF), child: Icon(Icons.add, size: 30, color: _kidAccent)),
              SizedBox(height: 10),
              Text('New friend', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
            ],
          ),
        ),
      ),
    );
  }
}

class _LessonCard extends StatelessWidget {
  final String title;
  final String subject;
  final int? count;
  final IconData? icon;
  final VoidCallback onTap;

  const _LessonCard({required this.title, required this.subject, required this.count, required this.onTap, this.icon});

  @override
  Widget build(BuildContext context) {
    final resolvedIcon = icon ?? (subject == 'safety' ? Icons.shield_rounded : Icons.school_rounded);
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      color: Colors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 16),
          child: Row(
            children: [
              CircleAvatar(radius: 26, backgroundColor: _kidAccent.withValues(alpha: 0.15), child: Icon(resolvedIcon, color: _kidAccent, size: 26)),
              const SizedBox(width: 16),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
                      if (count != null)
                        Text('$count questions', style: const TextStyle(fontSize: 12.5, color: Colors.black45)),
                  ],
                ),
              ),
              const Icon(Icons.chevron_right_rounded, color: Colors.black26),
            ],
          ),
        ),
      ),
    );
  }
}
