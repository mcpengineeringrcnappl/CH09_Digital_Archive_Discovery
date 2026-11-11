import { describe, expect, it } from 'vitest'
import { topics } from './archiveKnowledge'

describe('Chapter 9 learning topics', () => {
  it('provides seven topics with seven questions each', () => {
    expect(topics).toHaveLength(7)
    expect(topics.every((topic) => topic.quiz.length === 7)).toBe(true)
  })

  it('keeps every quiz answer within its option set', () => {
    for (const topic of topics) for (const question of topic.quiz) {
      expect(question.answer).toBeGreaterThanOrEqual(0)
      expect(question.answer).toBeLessThan(question.options.length)
    }
  })
})
