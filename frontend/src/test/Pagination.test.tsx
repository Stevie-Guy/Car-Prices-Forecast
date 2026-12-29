import { expect, it } from 'vitest';
import { pageItems } from '../components/Pagination';

it('shows the first, the neighbouring and the last page, without gaps of a single page', () => {
  expect(pageItems(1, 1)).toEqual([1]);
  expect(pageItems(1, 20)).toEqual([1, 2, 'gap', 20]);
  expect(pageItems(3, 20)).toEqual([1, 2, 3, 4, 'gap', 20]);
  expect(pageItems(4, 20)).toEqual([1, 2, 3, 4, 5, 'gap', 20]);
  expect(pageItems(10, 20)).toEqual([1, 'gap', 9, 10, 11, 'gap', 20]);
  expect(pageItems(20, 20)).toEqual([1, 'gap', 19, 20]);
});
