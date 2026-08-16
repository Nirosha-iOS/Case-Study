// Teacher reviews every LLM/rule-generated question before it can reach a
// child. This is the research contribution's front door (CLAUDE.md: no
// question may reach a child without passing through here), so it is built
// first and has to work before anything else does.

import 'package:flutter/material.dart';

import 'api.dart' as api;

class ApprovalScreen extends StatefulWidget {
  const ApprovalScreen({super.key});

  @override
  State<ApprovalScreen> createState() => _ApprovalScreenState();
}

class _ApprovalScreenState extends State<ApprovalScreen> {
  List<dynamic> _pending = [];
  bool _loading = true;
  String? _error;

  // Tallied for this visit to the screen only (TeacherDashboard rebuilds this
  // screen fresh every time the Approve tab is selected, so "this visit" is
  // exactly "since I opened this batch of reviewing") - not a server-side
  // concept, just what the completion summary reports.
  int _approvedCount = 0;
  int _rejectedCount = 0;
  bool _submitted = false;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _refresh() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final pending = await api.getPendingQuestions();
      setState(() {
        _pending = pending;
        _loading = false;
      });
    } catch (e) {
      setState(() {
        _error = 'Could not reach the backend: $e';
        _loading = false;
      });
    }
  }

  Future<void> _decide(int questionId, {required String status, String? partition, String? rejectReason}) async {
    try {
      await api.reviewQuestion(questionId, status: status, partition: partition, rejectReason: rejectReason);
      if (status == 'approved') {
        _approvedCount++;
      } else {
        _rejectedCount++;
      }
      _submitted = false; // new decisions were made since the last submit tap, if any
      await _refresh(); // reload from the server so the list always reflects true DB state
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Review failed: $e')));
      }
    }
  }

  Future<void> _submitReview() async {
    setState(() => _submitted = true);
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        icon: const Icon(Icons.celebration_rounded, color: Color(0xFF1F7A6C), size: 40),
        title: const Text('Review submitted!'),
        content: Text(
          _rejectedCount > 0
              ? '$_approvedCount question(s) approved and $_rejectedCount rejected. '
                  'Approved practice questions are now available to students.'
              : '$_approvedCount question(s) approved. They are now available to students.',
        ),
        actions: [FilledButton(onPressed: () => Navigator.of(context).pop(), child: const Text('OK'))],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
          child: Row(
            children: [
              Text(
                _loading ? 'Loading…' : '${_pending.length} pending question(s)',
                style: Theme.of(context).textTheme.titleSmall?.copyWith(color: Colors.black54),
              ),
              const Spacer(),
              IconButton(icon: const Icon(Icons.refresh), tooltip: 'Refresh', onPressed: _refresh),
            ],
          ),
        ),
        Expanded(child: _buildBody()),
      ],
    );
  }

  Widget _buildBody() {
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_error != null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Text(_error!, textAlign: TextAlign.center),
            const SizedBox(height: 12),
            ElevatedButton(onPressed: _refresh, child: const Text('Retry')),
          ]),
        ),
      );
    }
    if (_pending.isEmpty) {
      final reviewedSomething = _approvedCount + _rejectedCount > 0;
      if (!reviewedSomething) {
        return const Center(child: Text('No pending questions. Generate some from a lesson first.'));
      }
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Icon(
              _submitted ? Icons.check_circle_rounded : Icons.fact_check_rounded,
              size: 56,
              color: const Color(0xFF1F7A6C),
            ),
            const SizedBox(height: 16),
            const Text('All caught up!', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
            const SizedBox(height: 6),
            Text(
              '$_approvedCount approved · $_rejectedCount rejected this session',
              style: const TextStyle(color: Colors.black54),
            ),
            const SizedBox(height: 20),
            FilledButton.icon(
              icon: Icon(_submitted ? Icons.check : Icons.send_rounded),
              label: Text(_submitted ? 'Submitted' : 'Submit Review'),
              onPressed: _submitReview,
            ),
          ]),
        ),
      );
    }
    return ListView.builder(
      padding: const EdgeInsets.all(12),
      itemCount: _pending.length,
      itemBuilder: (context, index) => _QuestionCard(
        question: _pending[index],
        onDecide: _decide,
      ),
    );
  }
}

class _QuestionCard extends StatelessWidget {
  final Map<String, dynamic> question;
  final Future<void> Function(int id, {required String status, String? partition, String? rejectReason}) onDecide;

  const _QuestionCard({required this.question, required this.onDecide});

  @override
  Widget build(BuildContext context) {
    final options = List<String>.from(question['options'] as List);
    final correctIndex = question['correct_index'] as int;
    final id = question['id'] as int;

    return Card(
      margin: const EdgeInsets.only(bottom: 16),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Chip(label: Text(question['topic_name'] as String? ?? 'Untitled topic')),
                const SizedBox(width: 8),
                Chip(
                  label: Text((question['generator'] as String).toUpperCase()),
                  backgroundColor: question['generator'] == 'llm'
                      ? Colors.deepPurple.shade50
                      : Colors.blueGrey.shade50,
                ),
              ],
            ),
            const SizedBox(height: 12),
            Text(question['question'] as String, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            for (int i = 0; i < options.length; i++)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Row(
                  children: [
                    Icon(
                      i == correctIndex ? Icons.check_circle : Icons.circle_outlined,
                      size: 18,
                      color: i == correctIndex ? Colors.green : Colors.grey,
                    ),
                    const SizedBox(width: 8),
                    Expanded(child: Text(options[i])),
                  ],
                ),
              ),
            const SizedBox(height: 8),
            Text(
              'Source: "${question['source_sentence']}"',
              style: Theme.of(context).textTheme.bodySmall?.copyWith(fontStyle: FontStyle.italic),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                ElevatedButton(
                  onPressed: () => onDecide(id, status: 'approved', partition: 'practice'),
                  child: const Text('Approve (practice)'),
                ),
                OutlinedButton(
                  onPressed: () => onDecide(id, status: 'approved', partition: 'holdback'),
                  child: const Text('Approve as test item'),
                ),
                TextButton(
                  onPressed: () => onDecide(id, status: 'rejected', rejectReason: 'wrong_answer'),
                  style: TextButton.styleFrom(foregroundColor: Colors.red),
                  child: const Text('Reject - wrong answer'),
                ),
                TextButton(
                  onPressed: () => onDecide(id, status: 'rejected', rejectReason: 'unclear'),
                  style: TextButton.styleFrom(foregroundColor: Colors.orange.shade800),
                  child: const Text('Reject - unclear'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
