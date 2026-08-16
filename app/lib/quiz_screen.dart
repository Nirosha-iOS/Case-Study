// The child's screen. Deliberately calm: no score, no countdown, no red X,
// no negative sound - a wrong answer gets a gentle explanation and the quiz
// moves on, because this is a learning tool for 5-8 year olds, not a game
// with winners and losers. The session ends after a fixed 7 minutes (or
// sooner, if every ready question has been answered) rather than a fixed
// question count, so a struggling child isn't stuck grinding through a long
// list and a confident child doesn't get cut off mid-flow.
//
// Who is playing and what they're practising is decided one screen earlier,
// in StudentHomeScreen - by the time this screen opens, both are already
// known, so its whole job is just: ask, listen, answer, encourage, repeat.
//
// Every answer gets the same treatment now: a message, then an explicit
// Next tap - no auto-advance on a correct answer, so pacing is always the
// child's own, not something that quietly speeds up depending on whether
// they got it right.
//
// Each answer is still saved the instant it's given (POST /answer), not
// batched up for a final submit - the adaptive selector needs the child's
// updated knowledge state to pick the NEXT question well, so there is no
// version of "review everything, then save" that doesn't also break
// adaptivity mid-session (see topic_selectors.py / bkt.py). What IS new:
// a full answer review the moment the session ends, and a one-tap Retest.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_tts/flutter_tts.dart';

import 'api.dart' as api;

const _sessionLength = Duration(minutes: 7);
const _kidAccent = Color(0xFFE07A2B);

class QuizScreen extends StatefulWidget {
  final int childId;
  final String childName;
  final int? lessonId; // null = adaptive across every ready subject
  final int totalQuestions; // size of the pool this session draws from, for the "N/Total" counter

  const QuizScreen({
    super.key,
    required this.childId,
    required this.childName,
    required this.totalQuestions,
    this.lessonId,
  });

  @override
  State<QuizScreen> createState() => _QuizScreenState();
}

enum _Stage { loadingQuestion, answering, showingExplanation, sessionOver, noQuestionsYet }

class _HistoryItem {
  final String question;
  final List<String> options;
  final int chosenIndex;
  final int correctIndex;
  final bool correct;

  _HistoryItem({
    required this.question,
    required this.options,
    required this.chosenIndex,
    required this.correctIndex,
    required this.correct,
  });
}

class _QuizScreenState extends State<QuizScreen> {
  final FlutterTts _tts = FlutterTts();

  Map<String, dynamic>? _question;
  int? _chosenIndex;
  Map<String, dynamic>? _answerResult; // set once the child has answered, holds correct_index + explanation
  _Stage _stage = _Stage.loadingQuestion;
  DateTime _sessionStart = DateTime.now();
  Timer? _sessionTimer;
  Stopwatch _questionStopwatch = Stopwatch();
  int _questionNumber = 0;
  final List<int> _seenIds = []; // every question id served this session, so none repeats
  bool _completedAllQuestions = false; // session ended because the pool ran out, not the clock
  final List<_HistoryItem> _history = [];

  @override
  void initState() {
    super.initState();
    _startSession();
  }

  @override
  void dispose() {
    _sessionTimer?.cancel();
    _tts.stop();
    super.dispose();
  }

  void _startSession() {
    _sessionStart = DateTime.now();
    _sessionTimer?.cancel();
    _sessionTimer = Timer.periodic(const Duration(seconds: 10), (_) => _checkSessionTime());
    _questionNumber = 0;
    _seenIds.clear();
    _completedAllQuestions = false;
    _history.clear();
    _loadNextQuestion();
  }

  void _checkSessionTime() {
    if (DateTime.now().difference(_sessionStart) >= _sessionLength) {
      _sessionTimer?.cancel();
      setState(() => _stage = _Stage.sessionOver);
    }
  }

  Future<void> _loadNextQuestion() async {
    setState(() => _stage = _Stage.loadingQuestion);
    final q = await api.nextQuestion(widget.childId, lessonId: widget.lessonId, excludeIds: _seenIds);
    if (!mounted) return;
    if (q == null) {
      // nothing left unseen: if we'd already answered at least one this
      // session, that means the whole pool is exhausted - a completion, not
      // an empty-app state, so it gets the review screen, not the "ask a
      // teacher" message
      _sessionTimer?.cancel();
      setState(() {
        _completedAllQuestions = _seenIds.isNotEmpty;
        _stage = _completedAllQuestions ? _Stage.sessionOver : _Stage.noQuestionsYet;
      });
      return;
    }
    _seenIds.add(q['id'] as int);
    setState(() {
      _question = q;
      _chosenIndex = null;
      _answerResult = null;
      _questionNumber++;
      _stage = _Stage.answering;
    });
    _questionStopwatch = Stopwatch()..start();
    await _speakQuestion();
  }

  /// generator_rule.py's fill-in-the-blank questions contain a literal run of
  /// underscores (e.g. "stop at the _____ of the footpath") for on-screen
  /// display. Read aloud unchanged, most TTS engines spell that out as
  /// "underscore" once per character instead of pausing - so the SPOKEN text
  /// swaps any run of underscores for the single word "blank", while the
  /// text actually shown on screen (_question!['question']) is untouched.
  static final _underscoreRun = RegExp('_+');

  Future<void> _speakQuestion() async {
    if (_question == null) return;
    // WITHOUT this stop(), tapping an answer before the previous question
    // finished being read left its speech queued rather than cancelled (the
    // Web Speech API - and most native TTS engines - enqueue overlapping
    // speak() calls instead of interrupting), so the NEW question's audio
    // played only after the OLD one finished - sounding like "the previous
    // question is still reading" right after Next was tapped.
    //
    // The delay below is not decorative: calling speak() immediately after
    // stop() (Web Speech API's cancel()) hits a well-known Chrome race where
    // the new utterance is silently dropped - no error, it just never
    // plays - because the engine hasn't finished tearing down the cancelled
    // one yet. That produced exactly the symptom "next question's audio
    // needs a manual tap to work": the automatic call landed inside the
    // race window, a later manual tap (with more time elapsed) did not.
    await _tts.stop();
    await Future.delayed(const Duration(milliseconds: 250));
    final options = List<String>.from(_question!['options'] as List);
    final questionForSpeech = (_question!['question'] as String).replaceAll(_underscoreRun, 'blank');
    final toRead = '$questionForSpeech. ${options.join('. ')}';
    await _tts.speak(toRead);
  }

  Future<void> _choose(int index) async {
    if (_stage != _Stage.answering) return;
    _questionStopwatch.stop();
    setState(() => _chosenIndex = index);

    final result = await api.submitAnswer(
      childId: widget.childId,
      questionId: _question!['id'] as int,
      chosenIndex: index,
      seconds: _questionStopwatch.elapsedMilliseconds / 1000.0,
    );
    if (!mounted) return;

    _history.add(_HistoryItem(
      question: _question!['question'] as String,
      options: List<String>.from(_question!['options'] as List),
      chosenIndex: index,
      correctIndex: result['correct_index'] as int,
      correct: result['correct'] as bool,
    ));

    // same treatment either way: show the message, wait for an explicit
    // Next tap (see _buildQuestion) - no auto-advance, so a quick correct
    // answer doesn't silently move faster than a wrong one
    setState(() {
      _answerResult = result;
      _stage = _Stage.showingExplanation;
    });
  }

  @override
  Widget build(BuildContext context) {
    return Theme(
      data: Theme.of(context).copyWith(
        colorScheme: Theme.of(context).colorScheme.copyWith(primary: _kidAccent),
      ),
      child: Scaffold(
        backgroundColor: const Color(0xFFFBF6EF),
        appBar: AppBar(title: Text('${widget.childName}\'s Quiz')),
        body: SafeArea(child: _buildBody()),
      ),
    );
  }

  Widget _buildBody() {
    switch (_stage) {
      case _Stage.loadingQuestion:
        return const Center(child: CircularProgressIndicator());
      case _Stage.answering:
      case _Stage.showingExplanation:
        return _buildQuestion();
      case _Stage.sessionOver:
        return _buildSessionOver();
      case _Stage.noQuestionsYet:
        return Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              const Icon(Icons.hourglass_empty_rounded, size: 56, color: Colors.black38),
              const SizedBox(height: 16),
              const Text(
                'No questions are ready yet.\nAsk a teacher to approve some first!',
                style: TextStyle(fontSize: 18),
                textAlign: TextAlign.center,
              ),
            ]),
          ),
        );
    }
  }

  Widget _buildQuestion() {
    final question = _question!;
    final options = List<String>.from(question['options'] as List);
    final showingExplanation = _stage == _Stage.showingExplanation;
    final correctIndex = _answerResult?['correct_index'] as int?;

    return Padding(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              decoration: BoxDecoration(color: _kidAccent.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(20)),
              child: Text(
                widget.totalQuestions > 0 ? 'Question $_questionNumber/${widget.totalQuestions}' : 'Question $_questionNumber',
                style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: _kidAccent),
              ),
            ),
          ]),
          const SizedBox(height: 14),
          Row(children: [
            IconButton.filledTonal(icon: const Icon(Icons.volume_up_rounded), onPressed: _speakQuestion),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                question['question'] as String,
                style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w700),
              ),
            ),
          ]),
          const SizedBox(height: 20),
          Expanded(
            child: ListView.builder(
              itemCount: options.length,
              itemBuilder: (context, i) {
                final isChosen = _chosenIndex == i;
                final isCorrectOption = showingExplanation && correctIndex == i;
                // the option that was actually tapped, when it turned out to be
                // wrong - WITHOUT this, only the correct answer ever got
                // highlighted after answering, so a wrong tap showed no mark at
                // all and it looked like the app had picked something else on
                // its own, not that the child's own tap just wasn't drawn
                final isWrongChoice = showingExplanation && isChosen && !isCorrectOption;

                Color cardColor = Colors.white;
                Color borderColor = const Color(0xFFE7E2D8);
                if (showingExplanation) {
                  if (isCorrectOption) {
                    cardColor = const Color(0xFFE6F4EA);
                    borderColor = const Color(0xFF1F7A6C);
                  } else if (isWrongChoice) {
                    cardColor = const Color(0xFFFDEEDF);
                    borderColor = _kidAccent;
                  }
                } else if (isChosen) {
                  cardColor = const Color(0xFFFDEEDF);
                  borderColor = _kidAccent;
                }
                return Container(
                  margin: const EdgeInsets.symmetric(vertical: 7),
                  decoration: BoxDecoration(
                    color: cardColor,
                    borderRadius: BorderRadius.circular(18),
                    border: Border.all(color: borderColor, width: 2),
                  ),
                  child: Material(
                    color: Colors.transparent,
                    child: InkWell(
                      borderRadius: BorderRadius.circular(18),
                      // once answered, further taps are ignored server-side too
                      // (_choose returns early outside _Stage.answering) - null
                      // here just also drops the tap ripple/highlight response,
                      // so a "locked" option doesn't look tappable anymore
                      onTap: showingExplanation ? null : () => _choose(i),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 18, horizontal: 20),
                        child: Row(children: [
                          if (isCorrectOption) ...[
                            const Icon(Icons.check_circle_rounded, color: Color(0xFF1F7A6C), size: 26),
                            const SizedBox(width: 10),
                          ] else if (isWrongChoice) ...[
                            const Icon(Icons.cancel_rounded, color: _kidAccent, size: 26),
                            const SizedBox(width: 10),
                          ],
                          Expanded(
                            child: Text(options[i], style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
                          ),
                        ]),
                      ),
                    ),
                  ),
                );
              },
            ),
          ),
          if (showingExplanation) ...[
            // No "Well done!" / hint message box here on purpose - the
            // correct option is already highlighted green above, and the
            // full right-vs-wrong breakdown appears on the end-of-session
            // review screen. Mid-quiz, all a child sees is the highlight
            // and this one button, so pacing stays entirely in their hands.
            const SizedBox(height: 6),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: _kidAccent,
                  padding: const EdgeInsets.symmetric(vertical: 16),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                  textStyle: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
                ),
                onPressed: () async {
                  _checkSessionTime();
                  if (_stage != _Stage.sessionOver) await _loadNextQuestion();
                },
                child: const Text('Next'),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildSessionOver() {
    final correctCount = _history.where((h) => h.correct).length;

    if (_history.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            const Icon(Icons.emoji_events_rounded, size: 72, color: _kidAccent),
            const SizedBox(height: 16),
            Text(
              'Quiz time is over for now, ${widget.childName}.',
              style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 24),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: _kidAccent),
              onPressed: () => Navigator.of(context).pop(),
              child: const Text('Done'),
            ),
          ]),
        ),
      );
    }

    return Column(
      children: [
        Container(
          width: double.infinity,
          padding: const EdgeInsets.fromLTRB(24, 24, 24, 20),
          color: _kidAccent.withValues(alpha: 0.10),
          child: Column(children: [
            const Icon(Icons.emoji_events_rounded, size: 56, color: _kidAccent),
            const SizedBox(height: 12),
            Text(
              _completedAllQuestions ? 'You did every question, ${widget.childName}!' : 'Great work, ${widget.childName}!',
              style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 4),
            Text(
              'You answered ${_history.length} question(s) and got $correctCount right.',
              style: const TextStyle(fontSize: 15, color: Colors.black54),
              textAlign: TextAlign.center,
            ),
          ]),
        ),
        Expanded(
          child: ListView.builder(
            padding: const EdgeInsets.all(16),
            itemCount: _history.length,
            itemBuilder: (context, i) {
              final item = _history[_history.length - 1 - i]; // most recent first
              return Container(
                margin: const EdgeInsets.only(bottom: 10),
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: item.correct ? const Color(0xFF1F7A6C) : const Color(0xFFE7E2D8)),
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(
                      item.correct ? Icons.check_circle_rounded : Icons.cancel_rounded,
                      color: item.correct ? const Color(0xFF1F7A6C) : Colors.black38,
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(item.question, style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600)),
                          const SizedBox(height: 4),
                          Text('Your answer: ${item.options[item.chosenIndex]}', style: const TextStyle(fontSize: 13, color: Colors.black54)),
                          if (!item.correct)
                            Text(
                              'Correct answer: ${item.options[item.correctIndex]}',
                              style: const TextStyle(fontSize: 13, color: Color(0xFF1F7A6C), fontWeight: FontWeight.w600),
                            ),
                        ],
                      ),
                    ),
                  ],
                ),
              );
            },
          ),
        ),
        Padding(
          padding: const EdgeInsets.all(16),
          child: Row(children: [
            Expanded(
              child: OutlinedButton.icon(
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('Retest'),
                onPressed: _startSession,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: FilledButton(
                style: FilledButton.styleFrom(backgroundColor: _kidAccent),
                onPressed: () => Navigator.of(context).pop(),
                child: const Text('Done'),
              ),
            ),
          ]),
        ),
      ],
    );
  }
}
