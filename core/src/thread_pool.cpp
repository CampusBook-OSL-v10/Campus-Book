#include "thread_pool.h"

#include <unistd.h>

#include <cerrno>
#include <cstring>

namespace cb {

bool ThreadPool::start() {
  args_.resize(n_workers_);
  for (size_t i = 0; i < n_workers_; ++i) {
    args_[i] = WorkerArg{this, i};
    pthread_t tid;
    int rc = pthread_create(&tid, nullptr, &ThreadPool::thread_main, &args_[i]);
    if (rc != 0) {
      log_error("pthread_create (worker %zu): %s", i, strerror(rc));
      shutdown();  // stop the workers that did start
      return false;
    }
    threads_.push_back(tid);
  }
  started_ = true;
  return true;
}

void* ThreadPool::thread_main(void* arg) {
  WorkerArg* a = static_cast<WorkerArg*>(arg);
  a->pool->worker_loop(a->index);
  return nullptr;
}

void ThreadPool::worker_loop(size_t index) {
  name_this_thread("cb-worker-" + std::to_string(index));
  log_info("worker %zu started", index);
  for (;;) {
    int fd = -1;
    {
      Guard g(mu_);
      while (queue_.empty() && !stopping_) not_empty_.wait(mu_);  // sleep until work
      if (stopping_) break;
      fd = queue_.front();
      queue_.pop_front();
    }
    handler_(fd);  // serve the client without holding the queue lock
    if (close(fd) != 0 && errno != EINTR) log_error("close(fd=%d): %s", fd, strerror(errno));
  }
  log_info("worker %zu exiting", index);
}

bool ThreadPool::submit(int fd) {
  {
    Guard g(mu_);
    if (stopping_ || queue_.size() >= capacity_) return false;
    queue_.push_back(fd);
  }
  not_empty_.notify_one();  // wake exactly one sleeping worker
  return true;
}

void ThreadPool::shutdown() {
  {
    Guard g(mu_);
    if (stopping_ && threads_.empty()) return;
    stopping_ = true;
  }
  not_empty_.notify_all();
  for (pthread_t t : threads_) {
    int rc = pthread_join(t, nullptr);  // joining is what prevents zombie threads
    if (rc != 0) log_error("pthread_join: %s", strerror(rc));
  }
  threads_.clear();
  Guard g(mu_);
  for (int fd : queue_) {
    if (close(fd) != 0 && errno != EINTR) log_error("close(fd=%d): %s", fd, strerror(errno));
  }
  queue_.clear();
}

}  // namespace cb
