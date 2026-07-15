from app.agent.models.clarification import ClarificationOption, ClarificationRecord


class ClarificationService:
    def __init__(self) -> None:
        self._records: dict[tuple[str, str], ClarificationRecord] = {}
        self._pending_by_thread: dict[str, str] = {}

    def create_pending(
        self,
        thread_key: str,
        clarification_id: str,
        question: str,
        options: list[ClarificationOption],
        allow_multiple: bool,
        allow_free_text: bool,
    ) -> ClarificationRecord:
        if thread_key in self._pending_by_thread:
            raise ValueError("already pending")
        rec = ClarificationRecord(
            thread_key=thread_key,
            clarification_id=clarification_id,
            question=question,
            options=options,
            allow_multiple=allow_multiple,
            allow_free_text=allow_free_text,
        )
        self._records[(thread_key, clarification_id)] = rec
        self._pending_by_thread[thread_key] = clarification_id
        return rec

    def get(self, thread_key: str, clarification_id: str) -> ClarificationRecord | None:
        return self._records.get((thread_key, clarification_id))

    def get_pending(self, thread_key: str) -> ClarificationRecord | None:
        clarification_id = self._pending_by_thread.get(thread_key)
        if clarification_id is None:
            return None
        return self._records.get((thread_key, clarification_id))

    def validate_answer(
        self,
        thread_key: str,
        clarification_id: str,
        selected_option_ids: list[str],
        free_text: str | None,
    ) -> dict:
        """Validate selection and build resume payload without mutating status."""
        rec = self._records.get((thread_key, clarification_id))
        if rec is None:
            raise KeyError(clarification_id)
        if rec.status == "answered":
            raise ValueError("already answered")
        if rec.status == "cancelled":
            raise ValueError("already cancelled")

        has_free_text = bool(free_text and free_text.strip())
        if not selected_option_ids and not (rec.allow_free_text and has_free_text):
            raise ValueError("selection required")

        if not rec.allow_multiple and len(selected_option_ids) > 1:
            raise ValueError("single selection only")

        option_ids = {opt.id for opt in rec.options}
        for option_id in selected_option_ids:
            if option_id not in option_ids:
                raise ValueError("invalid option")

        labels_by_id = {opt.id: opt.label for opt in rec.options}
        selected_labels = [labels_by_id[option_id] for option_id in selected_option_ids]
        return {
            "clarification_id": clarification_id,
            "question": rec.question,
            "selected_option_ids": selected_option_ids,
            "selected_labels": selected_labels,
            "free_text": free_text or "",
            "cancelled": False,
        }

    def mark_answered(
        self,
        thread_key: str,
        clarification_id: str,
        answer: dict,
    ) -> None:
        """Commit pending clarification as answered (after resume stream starts)."""
        rec = self._records.get((thread_key, clarification_id))
        if rec is None:
            raise KeyError(clarification_id)
        if rec.status == "answered":
            raise ValueError("already answered")
        if rec.status == "cancelled":
            raise ValueError("already cancelled")
        rec.status = "answered"
        rec.answer = answer
        self._pending_by_thread.pop(thread_key, None)

    def validate_and_answer(
        self,
        thread_key: str,
        clarification_id: str,
        selected_option_ids: list[str],
        free_text: str | None,
    ) -> dict:
        answer = self.validate_answer(
            thread_key, clarification_id, selected_option_ids, free_text
        )
        self.mark_answered(thread_key, clarification_id, answer)
        return answer

    def cancel_pending(self, thread_key: str) -> ClarificationRecord | None:
        clarification_id = self._pending_by_thread.pop(thread_key, None)
        if clarification_id is None:
            return None
        rec = self._records.get((thread_key, clarification_id))
        if rec is None:
            return None
        rec.status = "cancelled"
        return rec

    def _reset_for_tests(self) -> None:
        self._records.clear()
        self._pending_by_thread.clear()


clarification_service = ClarificationService()
