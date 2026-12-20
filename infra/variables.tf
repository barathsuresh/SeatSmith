variable "region" {
  type    = string
  default = "us-east-1"
}

variable "project" {
  type    = string
  default = "seatsmith"
}

variable "extra_origins" {
  description = "Extra CORS origins (the Amplify site is always allowed)."
  type        = list(string)
  default     = ["http://localhost:5173"]
}

variable "solver_time_limit" {
  description = "Seconds the solver may spend improving a plan."
  type        = string
  default     = "1.0"
}

variable "log_retention_days" {
  type    = number
  default = 7
}

variable "throttle_rate" {
  description = "Steady requests/second for the whole API."
  type        = number
  default     = 20
}

variable "solve_throttle_rate" {
  description = "Steady requests/second for solve and resolve (the expensive routes)."
  type        = number
  default     = 5
}
