// thread_pool.h - a fixed pool of worker threads fed by a bounded queue.
//
// The accept loop (main thread) pushes connected socket fds into the queue;
// each worker pops one fd, serves that client until it disconnects, then pops the
// next. This is the classic producer-consumer problem:
//   * one mutex protects the queue,
//   * a condition variable lets idle workers sleep instead of spinning,
//   * the queue is bounded so a flood of clients cannot eat all memory.
#pragma once

#include <pthread.h>

#include <deque>
#include <functional>
#include <vector>

#include "util.h"

namespace cb {

class ThreadPool {
 public:
  using Handler = std::function<void(int fd)>;

  ThreadPool(size_t workers, size_t queue_capacity, Handler handler)
      : n_workers_(workers), capacity_(queue_capacity), handler_(std::move(handler)) {}
  ~ThreadPool() { shutdown(); }
  ThreadPool(const ThreadPool&) = delete;
  ThreadPool& operator=(const ThreadPool&) = delete;

  bool start();              // create the worker threads
  bool submit(int fd);       // false when the queue is full or the pool is stopping
  void shutdown();           // wake workers, join them, close unserved fds

 private:
  struct WorkerArg {
    ThreadPool* pool;
    size_t index;
  };
  static void* thread_main(void* arg);
  void worker_loop(size_t index);

  size_t n_workers_;
  size_t capacity_;
  Handler handler_;

  Mutex mu_;
  CondVar not_empty_;
  std::deque<int> queue_;
  bool stopping_ = false;
  bool started_ = false;
  std::vector<pthread_t> threads_;
  std::vector<WorkerArg> args_;
};

}  // namespace cb
