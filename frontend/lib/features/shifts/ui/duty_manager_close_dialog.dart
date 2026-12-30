import 'package:flutter/material.dart';
import 'package:frontend/core/theming/app_colors.dart';
import 'package:frontend/core/widgets/app_dialog.dart';
import 'package:frontend/core/widgets/dispose_controllers.dart';
import 'package:frontend/features/shifts/data/models/shift_models.dart';
import 'package:frontend/features/shifts/logic/reconcile.dart';

class ManagerCloseRequest {
  const ManagerCloseRequest({required this.cash, required this.lines});

  final String cash;
  final List<Map<String, String>> lines;
}

Future<ManagerCloseRequest?> showManagerCloseDialog(
  BuildContext context, {
  required DutyRecord duty,
}) {
  final closings = {
    for (final line in duty.lines) line.nozzleId: TextEditingController(),
  };
  final cash = TextEditingController();
  return showDialog<ManagerCloseRequest>(
    context: context,
    builder: (dialogContext) {
      return DisposeControllers(
        controllers: [...closings.values, cash],
        child: _ManagerCloseForm(
          duty: duty,
          closings: closings,
          cash: cash,
          dialogContext: dialogContext,
        ),
      );
    },
  );
}

class _ManagerCloseForm extends StatefulWidget {
  const _ManagerCloseForm({
    required this.duty,
    required this.closings,
    required this.cash,
    required this.dialogContext,
  });

  final DutyRecord duty;
  final Map<String, TextEditingController> closings;
  final TextEditingController cash;
  final BuildContext dialogContext;

  @override
  State<_ManagerCloseForm> createState() => _ManagerCloseFormState();
}

class _ManagerCloseFormState extends State<_ManagerCloseForm> {
  List<PreviewLine> get _previewLines {
    return [
      for (final line in widget.duty.lines)
        PreviewLine(
          opening: line.openingMeter,
          closing: widget.closings[line.nozzleId]?.text ?? '',
          unitPrice: line.unitPrice,
        ),
    ];
  }

  List<String> get _lineLabels {
    return [
      for (final line in widget.duty.lines) '${line.pumpCode} (${line.productName})',
    ];
  }

  DutyPreview? get _preview => previewDuty(lines: _previewLines, cash: widget.cash.text);

  @override
  Widget build(BuildContext context) {
    final preview = _preview;
    final started = widget.duty.openedOnLabel ??
        [
          if (widget.duty.businessDate.isNotEmpty) widget.duty.businessDate,
          if ((widget.duty.openedAtLabel ?? '').isNotEmpty) widget.duty.openedAtLabel!,
        ].join(' ');
    return AlertDialog(
      title: Text('إغلاق وردية ${widget.duty.fullName}'),
      content: SizedBox(
        width: 460,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'تاريخ الوردية: ${widget.duty.businessDate.isEmpty ? '—' : widget.duty.businessDate}',
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 4),
              Text(
                'بدء العهدة: ${started.isEmpty ? '—' : started}',
                style: const TextStyle(color: AppColors.onSurfaceVariant),
              ),
              if ((widget.duty.templateName ?? '').isNotEmpty) ...[
                const SizedBox(height: 4),
                Text(
                  'الوردية: ${widget.duty.templateName}',
                  style: const TextStyle(color: AppColors.onSurfaceVariant),
                ),
              ],
              const SizedBox(height: 12),
              const Text(
                'أدخل قراءات الإغلاق والمبلغ النقدي كما في محضر المشغّل. بعد الحفظ تبقى الوردية بانتظار الاعتماد.',
                style: TextStyle(height: 1.5),
              ),
              const SizedBox(height: 12),
              for (final line in widget.duty.lines) ...[
                Text(
                  '${line.pumpCode} • مسدس ${line.nozzleCode} — افتتاح ${line.openingMeter}',
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 6),
                TextField(
                  key: Key('manager-close-${line.nozzleId}'),
                  controller: widget.closings[line.nozzleId],
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: const InputDecoration(labelText: 'قراءة الإغلاق'),
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: 10),
              ],
              TextField(
                key: const Key('manager-close-cash'),
                controller: widget.cash,
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                decoration: const InputDecoration(
                  labelText: 'المبلغ النقدي المسلّم (د.ل)',
                ),
                onChanged: (_) => setState(() {}),
              ),
              const SizedBox(height: 10),
              Text(
                preview == null
                    ? 'ستظهر المطابقة بعد إدخال القراءات والمبلغ.'
                    : '${preview.phrase} • ${preview.expectedCash} د.ل • ${groupThousands(preview.liters)} لتر',
                style: TextStyle(
                  fontWeight: FontWeight.w700,
                  color: preview != null && preview.kind != 'match'
                      ? AppColors.error
                      : AppColors.success,
                ),
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(widget.dialogContext),
          child: const Text('إلغاء'),
        ),
        FilledButton(
          key: const Key('manager-close-submit'),
          onPressed: () => _submit(context),
          child: const Text('حفظ الإغلاق'),
        ),
      ],
    );
  }

  Future<void> _submit(BuildContext formContext) async {
    final validationError = validateCloseFields(
      lines: _previewLines,
      lineLabels: _lineLabels,
      cash: widget.cash.text,
    );
    if (validationError != null) {
      await showAppDialog<void>(
        context: formContext,
        title: 'تحقق من البيانات',
        icon: Icons.error_outline,
        content: Text(validationError),
        actions: [
          FilledButton(
            onPressed: () => Navigator.of(formContext, rootNavigator: true).pop(),
            child: const Text('حسناً'),
          ),
        ],
      );
      return;
    }
    Navigator.pop(
      widget.dialogContext,
      ManagerCloseRequest(
        cash: widget.cash.text.trim(),
        lines: [
          for (final line in widget.duty.lines)
            {
              'nozzle_id': line.nozzleId,
              'closing_meter': widget.closings[line.nozzleId]!.text.trim(),
            },
        ],
      ),
    );
  }
}
